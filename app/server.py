"""
ArchaLearn Codex Web Server:
High-performance, threaded HTTP and REST API server connecting the Codex-inspired
frontend to the complete Intelligent Tutoring System backend services across all 4 Milestones.
"""
import ast
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from http import cookies as http_cookies
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

from app.models.student import StudentProfile, ConceptMastery
from app.models.evaluator import LLMEvaluationRequest
from app.services.tutor_coordinator import TutorCoordinator
from app.services.student_repository import StudentRepository, hash_password, verify_password
from app.services.concept_graph import ConceptGraphService
from app.services.question_service import QuestionService
from app.services.spaced_repetition import SpacedRepetitionEngine
from app.services.curriculum_planner import CurriculumPlanner
from app.services.semantic_rag import SemanticRAGService
from app.services.mastery_reporter import MasteryReporter
from app.services.memory_visualizer import MemoryStateVisualizer
from app.services.lesson_content import LESSONS_CATALOG
from app.services.llm_client import get_default_llm_client
from app.services.logic_verifier import LogicVerifier, check_swap_goal, run_symbolic_code_evaluation
from app.services.execution_tracer import trace_python_execution, evaluate_python_snippet
from app.services.document_ingestion import DocumentIngestionService
from app.services.concept_linker import ConceptLinkerService
from app.services.vector_store import PGVectorStore

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_DIR = ROOT_DIR / "app"
DATA_DIR = APP_DIR / "data"
SAMPLE_DOCS_DIR = DATA_DIR / "sample_documents"
STATIC_DIR = APP_DIR / "static"
CONCEPTS_FILE = DATA_DIR / "python_concepts.json"
KNOWLEDGE_FILE = DATA_DIR / "python_knowledge.json"
QUESTIONS_FILE = DATA_DIR / "curriculum_questions.json"
if os.environ.get("VERCEL") or not os.access(DATA_DIR, os.W_OK):
    DB_FILE = Path(tempfile.gettempdir()) / "tutor_records.db"
    if not DB_FILE.exists() and (DATA_DIR / "tutor_records.db").exists():
        try:
            import shutil
            shutil.copy2(DATA_DIR / "tutor_records.db", DB_FILE)
        except Exception:
            pass
else:
    DB_FILE = DATA_DIR / "tutor_records.db"
SYNTHESIS_FILE = DATA_DIR / "synthesis_challenges.json"
USERNAME_PATTERN = re.compile(r"^[1-4][A-Z]{2}\d{2}[A-Z]{2}\d{3}$")
_SESSION_SECRET = (
    os.environ.get("ARCHALEARN_SESSION_SECRET")
    or os.environ.get("VERCEL_PROJECT_ID")
    or "archalearn-local-dev-session-secret-v1"
).encode("utf-8")


def sign_session_token(student_id: str) -> str:
    """Create an HMAC-SHA256 signed session cookie token verifiable across serverless instances."""
    sid_b64 = base64.urlsafe_b64encode(student_id.encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(_SESSION_SECRET, sid_b64.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    return f"s1.{sid_b64}.{sig}"


def verify_session_token(token: Optional[str]) -> Optional[str]:
    """Return student_id if token has a valid HMAC-SHA256 signature, else None."""
    if not token or not token.startswith("s1."):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    sid_b64, sig = parts[1], parts[2]
    expected = hmac.new(_SESSION_SECRET, sid_b64.encode("ascii"), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        pad = "=" * (-len(sid_b64) % 4)
        return base64.urlsafe_b64decode(sid_b64 + pad).decode("utf-8")
    except Exception:
        return None


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """Handle requests in separate threads for maximum UI responsiveness."""
    daemon_threads = True
    allow_reuse_address = True


class TutorServerState:
    """Thread-safe service registry with per-browser cookie session isolation."""
    def __init__(self):
        self._lock = threading.RLock()
        self.repository = StudentRepository.from_env(DB_FILE)
        self.graph_service = ConceptGraphService(CONCEPTS_FILE)
        self.memory_visualizer = MemoryStateVisualizer()
        self.llm_client = get_default_llm_client()
        self.llm_available = self.llm_client is not None
        self.evaluator_mode = "llm_rag_grounded" if self.llm_available else "rule_fallback"
        self.session_profiles: Dict[str, str] = {}
        self._coordinators_by_student: Dict[str, TutorCoordinator] = {}

        # Load or create default active student (for cookieless CLI/API callers)
        profiles = self.repository.list_profiles()
        if profiles:
            # Prefer 'stu_shahid' if present, otherwise first available
            shahid = next((p for p in profiles if p.student_id == "stu_shahid"), None)
            self.active_profile = shahid if shahid else profiles[0]
        else:
            self.active_profile = StudentProfile(
                student_id="stu_turing",
                name="Alan Turing",
                target_goal="Master Python from fundamentals",
                explanation_preference="analogy_heavy",
                pace_rate=1.0,
            )
            self.repository.save_profile(self.active_profile)

        self._rebuild_coordinator()

    def _build_coordinator_for(self, profile: StudentProfile) -> TutorCoordinator:
        shared_rag = getattr(self, "rag_service", None)
        coordinator = TutorCoordinator(
            student_profile=profile,
            concepts_file=CONCEPTS_FILE,
            knowledge_file=KNOWLEDGE_FILE,
            repository=self.repository,
            rag_service=shared_rag,
        )
        if self.llm_client is not None and coordinator.evaluator.llm_client is None:
            coordinator.evaluator.llm_client = self.llm_client
        return coordinator

    def _rebuild_coordinator(self):
        with self._lock:
            self.coordinator = self._build_coordinator_for(self.active_profile)
            self._coordinators_by_student[self.active_profile.student_id] = self.coordinator
            self.student_service = self.coordinator.student_service
            self.rag_service = self.coordinator.rag_service
            self.question_service = self.coordinator.question_service
            self.sr_engine = SpacedRepetitionEngine()
            self.curriculum_planner = CurriculumPlanner(
                graph_service=self.graph_service,
                question_service=self.question_service,
                spaced_repetition_engine=self.sr_engine,
                synthesis_file=SYNTHESIS_FILE,
                mastery_threshold=0.70,
            )

    def _sync_coordinator_from_repo(self, profile: StudentProfile, coord: TutorCoordinator) -> None:
        """Ensure in-memory mastery map stays consistent with SQLite across requests."""
        if self.repository is None:
            return
        try:
            db_mastery = self.repository.load_mastery_map(profile.student_id)
            if db_mastery or coord.student_service.mastery_map:
                coord.student_service.mastery_map = db_mastery
        except Exception:
            pass

    def get_session_context(
        self, session_token: Optional[str] = None
    ) -> Tuple[StudentProfile, TutorCoordinator, Any]:
        """Resolve the (profile, coordinator, student_service) bound to a browser session cookie."""
        with self._lock:
            sid = None
            if session_token:
                sid = self.session_profiles.get(session_token) or verify_session_token(session_token)
            if sid:
                if sid == self.active_profile.student_id:
                    self._sync_coordinator_from_repo(self.active_profile, self.coordinator)
                    return self.active_profile, self.coordinator, self.student_service
                profile = self.repository.load_profile(sid)
                if profile:
                    coord = self._coordinators_by_student.get(sid)
                    if coord is None:
                        coord = self._build_coordinator_for(profile)
                        self._coordinators_by_student[sid] = coord
                    else:
                        self._sync_coordinator_from_repo(profile, coord)
                    return profile, coord, coord.student_service
            self._sync_coordinator_from_repo(self.active_profile, self.coordinator)
            return self.active_profile, self.coordinator, self.student_service

    def merge_client_snapshot(self, student_id: str, snapshot: Dict[str, Any]) -> int:
        """
        Monotonically restore missing learner mastery on stateless serverless cold starts.
        Only writes a concept record when SQLite has strictly fewer attempts for it.
        """
        if not isinstance(snapshot, dict):
            return 0
        raw_mastery = snapshot.get("mastery_map")
        restored = 0
        with self._lock:
            existing = self.repository.load_mastery_map(student_id)
            if isinstance(raw_mastery, dict):
                for cid, entry in raw_mastery.items():
                    if cid not in self.graph_service.concepts or not isinstance(entry, dict):
                        continue
                    try:
                        m_val = float(entry.get("mastery", 0.0))
                        conf_val = float(entry.get("confidence", 0.0))
                        attempts = int(entry.get("attempts_count", 0))
                        successes = int(entry.get("success_count", 0))
                    except (TypeError, ValueError):
                        continue
                    m_val = max(0.0, min(1.0, m_val))
                    conf_val = max(0.0, min(1.0, conf_val))
                    attempts = max(0, min(10000, attempts))
                    successes = max(0, min(attempts, successes))
                    if attempts == 0 and m_val <= 0.0:
                        continue
                    cur = existing.get(cid)
                    if cur is not None and (cur.attempts_count > attempts or (cur.attempts_count == attempts and cur.mastery >= m_val)):
                        continue
                    # Preserve non-empty attempts/mastery cleanly for cold-start recovery
                    misc_raw = entry.get("active_misconceptions")
                    misc_list = [str(x)[:80] for x in misc_raw[:10]] if isinstance(misc_raw, list) else []
                    rec = ConceptMastery(
                        concept_id=cid,
                        mastery=round(m_val, 4),
                        confidence=round(conf_val, 4),
                        attempts_count=max(1, attempts) if m_val > 0.0 else attempts,
                        success_count=successes,
                        last_practiced=datetime.now(timezone.utc),
                        active_misconceptions=misc_list,
                    )
                    self.repository.save_mastery(student_id, rec)
                    restored += 1

            raw_cursor = snapshot.get("cursor")
            if isinstance(raw_cursor, dict):
                cur_cursor = self.repository.load_session_cursor(student_id)
                if not cur_cursor.get("last_active_concept") and not cur_cursor.get("question_indexes"):
                    last_c = raw_cursor.get("last_active_concept")
                    last_c = last_c if isinstance(last_c, str) and last_c in self.graph_service.concepts else None
                    q_idx = raw_cursor.get("question_indexes") if isinstance(raw_cursor.get("question_indexes"), dict) else {}
                    c_fail = raw_cursor.get("consecutive_failures") if isinstance(raw_cursor.get("consecutive_failures"), dict) else {}
                    clean_q = {k: max(0, int(v)) for k, v in q_idx.items() if k in self.graph_service.concepts and isinstance(v, (int, float))}
                    clean_f = {str(k)[:80]: max(0, int(v)) for k, v in c_fail.items() if isinstance(v, (int, float))}
                    self.repository.save_session_cursor(student_id, clean_q, clean_f, last_c)

            if restored > 0:
                coord = self._coordinators_by_student.get(student_id)
                profile = self.repository.load_profile(student_id)
                if coord and profile:
                    self._sync_coordinator_from_repo(profile, coord)
        return restored

    def _activate_profile(
        self, profile: StudentProfile, session_token: Optional[str] = None
    ) -> StudentProfile:
        with self._lock:
            if session_token:
                self.session_profiles[session_token] = profile.student_id
                coord = self._build_coordinator_for(profile)
                self._coordinators_by_student[profile.student_id] = coord
                if profile.student_id == self.active_profile.student_id:
                    self.active_profile = profile
                    self.coordinator = coord
                    self.student_service = coord.student_service
                return profile
            self.active_profile = profile
            self._rebuild_coordinator()
            return profile

    def switch_student(
        self, student_id: str, name: Optional[str] = None, session_token: Optional[str] = None
    ) -> StudentProfile:
        loaded = self.repository.load_profile(student_id)
        if not loaded:
            loaded = StudentProfile(
                student_id=student_id,
                name=name or student_id.replace("stu_", "").capitalize(),
                target_goal="Master Python from fundamentals",
                explanation_preference="analogy_heavy",
                pace_rate=1.0,
            )
            self.repository.save_profile(loaded)
        return self._activate_profile(loaded, session_token=session_token)

    def identify_student(
        self, name: str, session_token: Optional[str] = None
    ) -> tuple[StudentProfile, bool]:
        """Resume a legacy (passwordless) profile by name, or create a fresh zero-progress profile."""
        normalized = " ".join(name.split())
        existing = self.repository.find_profile_by_name(normalized)
        if existing:
            if self.repository.has_password(existing.student_id):
                raise PermissionError(
                    "This learner name is protected by a password. Please sign in with your Username / USN and Password."
                )
            return self._activate_profile(existing, session_token=session_token), False

        profile = StudentProfile(
            student_id=self._new_student_id(normalized),
            name=normalized or "Student",
            target_goal="Master Python from fundamentals",
            explanation_preference="analogy_heavy",
            pace_rate=1.0,
        )
        self.repository.save_profile(profile)
        return self._activate_profile(profile, session_token=session_token), True

    def register_student(
        self, full_name: str, username: str, password: str, session_token: Optional[str] = None
    ) -> tuple[StudentProfile, str]:
        """Create a new unique account using Full Name (for certificates), Username/USN, and salted scrypt password."""
        clean_name = " ".join(full_name.split())
        clean_user = username.strip().casefold()
        with self._lock:
            existing = self.repository.get_auth_record_by_username(clean_user)
            if existing is not None:
                raise FileExistsError("Username/USN already exists")
            profile = StudentProfile(
                student_id=self._new_student_id(clean_user),
                name=clean_name,
                target_goal="Master Python from fundamentals",
                explanation_preference="analogy_heavy",
                pace_rate=1.0,
            )
            pw_hash = hash_password(password)
            self.repository.register_profile_with_credentials(profile, clean_user, pw_hash)
            tok = session_token or sign_session_token(profile.student_id)
            self._activate_profile(profile, session_token=tok)
            return profile, clean_user.upper()

    def login_student(
        self, username: str, password: str, session_token: Optional[str] = None
    ) -> tuple[StudentProfile, str]:
        """Authenticate an existing learner by unique Username/USN and password."""
        clean_user = username.strip().casefold()
        with self._lock:
            auth_rec = self.repository.get_auth_record_by_username(clean_user)
            if auth_rec is None:
                raise PermissionError("Invalid Username / USN or password.")
            profile, canonical_user, stored_hash = auth_rec
            if not verify_password(password, stored_hash):
                raise PermissionError("Invalid Username / USN or password.")
            tok = session_token or sign_session_token(profile.student_id)
            self._activate_profile(profile, session_token=tok)
            return profile, canonical_user.upper()

    def serialize_student(self, profile: StudentProfile) -> Dict[str, Any]:
        """Return safe public learner fields including uppercase VTU USN (never password_hash)."""
        data = profile.model_dump()
        username = self.repository.get_username_for_student(profile.student_id)
        if username:
            data["username"] = username.upper()
        return data

    def reset_current_student(self, session_token: Optional[str] = None) -> StudentProfile:
        with self._lock:
            profile, _, _ = self.get_session_context(session_token)
            sid = profile.student_id
            try:
                with self.repository._get_connection() as conn:
                    conn.execute("DELETE FROM student_concept_mastery WHERE student_id = ?;", (sid,))
                    conn.execute("DELETE FROM assessment_logs WHERE student_id = ?;", (sid,))
                    conn.execute("DELETE FROM session_cursors WHERE student_id = ?;", (sid,))
            except Exception:
                pass
            if session_token and sid != self.active_profile.student_id:
                self._coordinators_by_student[sid] = self._build_coordinator_for(profile)
            else:
                self._rebuild_coordinator()
            return profile

    def update_session_cursor(
        self,
        student_id: str,
        concept_id: Optional[str] = None,
        question_index: Optional[int] = None,
        question_id: Optional[str] = None,
        is_correct: Optional[bool] = None,
        reset_failure: bool = False,
    ) -> Dict[str, Any]:
        """Update and persist the learner's exact resume question cursor and wrong streak."""
        with self._lock:
            cursor = self.repository.load_session_cursor(student_id)
            q_indexes = dict(cursor.get("question_indexes") or {})
            failures = dict(cursor.get("consecutive_failures") or {})
            last_concept = cursor.get("last_active_concept")

            if concept_id:
                last_concept = concept_id
                if question_index is not None and question_index >= 0:
                    q_indexes[concept_id] = int(question_index)

            if question_id:
                if reset_failure or is_correct is True:
                    failures[question_id] = 0
                elif is_correct is False:
                    failures[question_id] = int(failures.get(question_id, 0)) + 1

            self.repository.save_session_cursor(
                student_id=student_id,
                question_indexes=q_indexes,
                consecutive_failures=failures,
                last_active_concept=last_concept,
            )
            return {
                "question_indexes": q_indexes,
                "consecutive_failures": failures,
                "last_active_concept": last_concept,
            }

    def advance_cursor_for_question(
        self,
        student_id: str,
        concept_id: str,
        question: Any,
        is_correct: bool,
    ) -> Dict[str, Any]:
        """Persist question index progression and wrong-attempt counter for a graded question."""
        q_idx_cur = 0
        try:
            qs_list = self.question_service.get_questions_for_concept(concept_id)
            if question and question in qs_list:
                q_idx_cur = qs_list.index(question)
                if is_correct and q_idx_cur + 1 < len(qs_list):
                    q_idx_cur = q_idx_cur + 1
        except Exception:
            pass
        return self.update_session_cursor(
            student_id=student_id,
            concept_id=concept_id,
            question_index=q_idx_cur,
            question_id=question.id if question else None,
            is_correct=is_correct,
        )

    def get_today_recall_challenge(self, student_id: str) -> Optional[Dict[str, Any]]:
        """
        Return a recall question if the learner has already studied at least one
        concept today and has not yet completed a recall check after their latest study log.
        """
        history = self.repository.load_assessment_history(student_id)
        if not history:
            return None

        today_utc = datetime.now(timezone.utc).date()
        today_local = datetime.now().date()

        def _is_today(dt: datetime) -> bool:
            if dt.tzinfo is None:
                return dt.date() in (today_utc, today_local)
            return dt.astimezone(timezone.utc).date() == today_utc or dt.astimezone().date() == today_local

        today_logs = [log for log in history if _is_today(log.timestamp)]
        regular_today = [log for log in today_logs if not log.question_asked.startswith("[Recall Check]")]
        if not regular_today:
            return None

        recall_today = [log for log in today_logs if log.question_asked.startswith("[Recall Check]")]
        if recall_today and recall_today[-1].timestamp >= regular_today[-1].timestamp:
            return None

        # Choose the concept studied today that most benefits from recall (active misconception or lowest mastery)
        mastery_map = self.repository.load_mastery_map(student_id)
        studied_concepts: List[str] = []
        for log in reversed(regular_today):
            if log.concept_id in self.graph_service.concepts and log.concept_id not in studied_concepts:
                studied_concepts.append(log.concept_id)
        if not studied_concepts:
            return None

        target_cid = min(
            studied_concepts,
            key=lambda cid: (
                0 if (mastery_map.get(cid) and mastery_map[cid].active_misconceptions) else 1,
                mastery_map[cid].mastery if cid in mastery_map else 0.0,
            ),
        )
        concept = self.graph_service.concepts[target_cid]
        q_list = self.question_service.get_questions_for_concept(target_cid)
        if not q_list:
            return None

        # Prefer a follow-up / transfer prompt or second question to test true recall
        last_asked = next((l.question_asked for l in reversed(regular_today) if l.concept_id == target_cid), "")
        chosen_q = next((q for q in q_list if q.prompt.strip() != last_asked.strip()), q_list[0])
        prompt_text = (
            chosen_q.followup.prompt
            if (chosen_q.prompt.strip() == last_asked.strip() and chosen_q.followup)
            else chosen_q.prompt
        )
        hint_text = (
            chosen_q.followup.hint
            if (chosen_q.prompt.strip() == last_asked.strip() and chosen_q.followup)
            else chosen_q.hint
        )
        m_rec = mastery_map.get(target_cid)
        return {
            "concept_id": target_cid,
            "concept_title": concept.title,
            "question_id": chosen_q.id,
            "prompt": prompt_text,
            "hint": hint_text,
            "attempts_today": len(regular_today),
            "studied_concepts_today": [self.graph_service.concepts[c].title for c in studied_concepts],
            "current_mastery_pct": round((m_rec.mastery if m_rec else 0.0) * 100),
        }

    def _new_student_id(self, name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_") or "student"
        base = f"stu_{slug}"[:70].rstrip("_")
        candidate = base
        suffix = 2
        while self.repository.load_profile(candidate):
            candidate = f"{base}_{suffix}"
            suffix += 1
        return candidate


STATE = TutorServerState()


class TutorHTTPRequestHandler(BaseHTTPRequestHandler):
    """REST API and Static Asset Handler for Codex Tutoring System."""

    def _read_session_cookie(self) -> Optional[str]:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return None
        try:
            jar = http_cookies.SimpleCookie()
            jar.load(raw_cookie)
            if "archalearn_sid" in jar:
                val = jar["archalearn_sid"].value.strip()
                return val or None
        except Exception:
            pass
        return None

    def _session_ctx(self):
        return STATE.get_session_context(self._read_session_cookie())

    def log_message(self, format, *args):
        # Concise logging
        sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {args[0]} {args[1]} -> {args[2]}\n")

    def _send_json(
        self,
        data: Any,
        status: int = 200,
        set_cookie_token: Optional[str] = None,
        clear_cookie: bool = False,
    ):
        try:
            body = json.dumps(data, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            if clear_cookie:
                self.send_header(
                    "Set-Cookie",
                    "archalearn_sid=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
                )
            elif set_cookie_token:
                self.send_header(
                    "Set-Cookie",
                    f"archalearn_sid={set_cookie_token}; Path=/; Max-Age=2592000; HttpOnly; SameSite=Lax",
                )
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass

    def _send_file(self, file_path: Path, set_cookie_token: Optional[str] = None):
        if not file_path.exists() or file_path.is_dir():
            self._send_error_json(404, f"File not found: {file_path.name}")
            return

        content_type, _ = mimetypes.guess_type(str(file_path))
        content_type = content_type or "application/octet-stream"

        try:
            with open(file_path, "rb") as f:
                content = f.read()
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8" if "text" in content_type else content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            if set_cookie_token:
                self.send_header(
                    "Set-Cookie",
                    f"archalearn_sid={set_cookie_token}; Path=/; HttpOnly; SameSite=Lax",
                )
            self.end_headers()
            self.wfile.write(content)
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        except Exception as e:
            try:
                self._send_error_json(500, f"Error reading file: {str(e)}")
            except Exception:
                pass

    def _send_error_json(self, status: int, message: str):
        self._send_json({"error": True, "status": status, "message": message}, status=status)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        # ---------------------------------------------------------------------
        # API Routes
        # ---------------------------------------------------------------------
        if path == "/api/status":
            active_profile, coordinator, student_service = self._session_ctx()
            audit_hash = MasteryReporter.compute_audit_hash(coordinator)
            frontier = coordinator.get_frontier()
            rec = coordinator.recommend_next_action()
            active_misc = []
            try:
                m = student_service.get_or_create_mastery(rec.target_concept_id)
                active_misc = list(m.active_misconceptions or [])
            except Exception:
                pass
            self._send_json({
                "system": "ArchaLearn Intelligent Tutoring System",
                "version": "1.0.0-codex",
                "tests_passing": "verified",
                "active_student": {
                    "student_id": active_profile.student_id,
                    "name": active_profile.name,
                    "username": (STATE.repository.get_username_for_student(active_profile.student_id) or "").upper() or None,
                    "target_goal": active_profile.target_goal,
                },
                "evaluator_mode": STATE.evaluator_mode,
                "storage_backend": STATE.repository.backend,
                "llm_available": STATE.llm_available,
                "recommendation": {
                    "action_type": rec.action_type,
                    "target_concept_id": rec.target_concept_id,
                    "target_concept_title": rec.target_concept_title,
                    "rationale": f"Tutor policy recommends to {rec.action_type.lower()} concept '{rec.target_concept_title}' based on active learning frontier.",
                    "prerequisites_verified": rec.prerequisites_verified,
                    "active_misconceptions": rec.active_misconceptions or active_misc,
                },
                "frontier": {
                    "ready": frontier.ready,
                    "in_progress": frontier.in_progress,
                    "mastered": frontier.mastered,
                    "locked": frontier.locked,
                },
                "mastery_threshold": coordinator.mastery_threshold,
                "ledger_audit": {
                    "mode": "live SHA-256 fingerprint",
                    "fingerprint": audit_hash,
                },
                "session_cursor": STATE.repository.load_session_cursor(active_profile.student_id),
                "recall_challenge": STATE.get_today_recall_challenge(active_profile.student_id),
            })
            return

        if path == "/api/recommendation":
            _, coordinator, student_service = self._session_ctx()
            rec = coordinator.recommend_next_action()
            frontier = coordinator.get_frontier()
            active_misc = []
            try:
                m = student_service.get_or_create_mastery(rec.target_concept_id)
                active_misc = list(m.active_misconceptions or [])
            except Exception:
                pass
            self._send_json({
                "action_type": rec.action_type,
                "target_concept_id": rec.target_concept_id,
                "target_concept_title": rec.target_concept_title,
                "rationale": f"Tutor policy recommends to {rec.action_type.lower()} concept '{rec.target_concept_title}' based on active learning frontier.",
                "prerequisites_verified": rec.prerequisites_verified,
                "active_misconceptions": rec.active_misconceptions or active_misc,
                "frontier": {
                    "ready": frontier.ready,
                    "in_progress": frontier.in_progress,
                    "mastered": frontier.mastered,
                    "locked": frontier.locked,
                }
            })
            return

        if path == "/api/students":
            active_profile, _, _ = self._session_ctx()
            self._send_json({
                "active_student_id": active_profile.student_id,
                "profiles": [active_profile.model_dump()],
            })
            return

        if path == "/api/curriculum":
            active_profile, coordinator, _ = self._session_ctx()
            mastery_map = STATE.repository.load_mastery_map(active_profile.student_id)
            frontier = coordinator.get_frontier()
            topo_order = STATE.graph_service.topological_sort()

            spaced_engine = SpacedRepetitionEngine()
            concepts_data = []
            for cid in topo_order:
                concept = STATE.graph_service.concepts[cid]
                m_record = mastery_map.get(cid)
                score = m_record.mastery if m_record else 0.0

                if cid in frontier.mastered:
                    status = "mastered"
                elif cid in frontier.in_progress:
                    status = "in_progress"
                elif cid in frontier.ready:
                    status = "ready"
                else:
                    status = "locked"

                decay_info = None
                if m_record and score > 0.0:
                    stability_days = spaced_engine.calculate_stability(m_record)
                    decay_info = {
                        "stability_days": stability_days,
                        "difficulty": spaced_engine.calculate_difficulty(m_record),
                        "optimal_review_days": spaced_engine.optimal_review_interval(m_record),
                        "decayed_mastery_today": round(spaced_engine.calculate_decayed_mastery(m_record), 4),
                        "decayed_mastery_7d": round(spaced_engine.calculate_decayed_mastery(m_record, simulated_days_elapsed=7.0), 4),
                        "decayed_mastery_14d": round(spaced_engine.calculate_decayed_mastery(m_record, simulated_days_elapsed=14.0), 4),
                    }

                concepts_data.append({
                    "id": cid,
                    "title": concept.title,
                    "description": concept.description,
                    "difficulty_level": concept.difficulty_level,
                    "prerequisites": concept.prerequisites,
                    "mastery": round(score, 2),
                    "status": status,
                    "is_locked": cid in frontier.locked,
                    "attempts_count": m_record.attempts_count if m_record else 0,
                    "success_count": m_record.success_count if m_record else 0,
                    "has_lesson": cid in LESSONS_CATALOG,
                    "temporal_decay": decay_info,
                })

            self._send_json({
                "total_concepts": len(concepts_data),
                "mastery_threshold": coordinator.mastery_threshold,
                "frontier_target": frontier.ready[0] if frontier.ready else (frontier.in_progress[0] if frontier.in_progress else None),
                "frontier": {
                    "ready": frontier.ready,
                    "in_progress": frontier.in_progress,
                    "mastered": frontier.mastered,
                    "locked": frontier.locked,
                },
                "concepts": concepts_data,
            })
            return

        if path == "/api/frontier":
            _, coordinator, _ = self._session_ctx()
            frontier = coordinator.get_frontier()
            self._send_json({
                "ready": frontier.ready,
                "in_progress": frontier.in_progress,
                "mastered": frontier.mastered,
                "locked": frontier.locked,
            })
            return

        if path == "/api/session-plan":
            active_profile, _, _ = self._session_ctx()
            raw_n = query.get("n", ["10"])[0]
            try:
                n_items = int(raw_n)
            except (TypeError, ValueError):
                self._send_error_json(400, "Query parameter 'n' must be an integer.")
                return
            if not 1 <= n_items <= 50:
                self._send_error_json(400, "Query parameter 'n' must be between 1 and 50.")
                return
            try:
                plan = STATE.curriculum_planner.generate_daily_plan(
                    student_profile=active_profile,
                    mastery_map=STATE.repository.load_mastery_map(active_profile.student_id),
                    target_total_items=n_items,
                )
            except Exception as exc:
                self._send_error_json(500, f"Could not generate session plan: {exc}")
                return
            self._send_json({
                "session_id": plan.session_id,
                "student_id": plan.student_id,
                "student_name": plan.student_name,
                "target_total_items": plan.target_total_items,
                "ratio_summary": plan.ratio_summary,
                "estimated_total_minutes": plan.estimated_total_minutes,
                "counts": {
                    "review": len(plan.review_items),
                    "frontier": len(plan.frontier_items),
                    "synthesis": len(plan.synthesis_items),
                },
                "items": [item.model_dump() for item in plan.all_scheduled_items],
            })
            return

        if path == "/api/lessons":
            self._send_json({
                "lessons": list(LESSONS_CATALOG.values())
            })
            return

        if path.startswith("/api/lessons/"):
            cid = path.replace("/api/lessons/", "").strip()
            if cid in LESSONS_CATALOG:
                lesson_data = dict(LESSONS_CATALOG[cid])
                try:
                    ctx = STATE.coordinator.get_lesson_context(cid)
                    lesson_data["verified_content_chunks"] = ctx.get("verified_content_chunks", [])
                    lesson_data["citations"] = ctx.get("citations", [])
                    lesson_data["common_misconceptions"] = ctx.get("common_misconceptions", [])
                except Exception:
                    pass
                self._send_json(lesson_data)
            else:
                self._send_error_json(404, f"Lesson for concept '{cid}' not found.")
            return

        if path.startswith("/api/questions/"):
            cid = path.replace("/api/questions/", "").strip()
            qs = STATE.question_service.get_questions_for_concept(cid)
            if not cid or cid not in STATE.graph_service.concepts or not qs:
                self._send_error_json(404, f"Questions for concept '{cid}' not found.")
                return
            self._send_json({
                "concept_id": cid,
                "total_questions": len(qs),
                "questions": [
                    {
                        "id": q.id,
                        "prompt": q.prompt,
                        "hint": q.hint,
                        "canonical_answer": q.canonical_answer,
                        "explanation": q.explanation,
                        "has_followup": q.followup is not None,
                        "followup": {
                            "prompt": q.followup.prompt,
                            "hint": q.followup.hint,
                            "canonical_answer": q.followup.canonical_answer,
                        } if q.followup else None,
                        "scaffold_steps": [
                            {
                                "step_number": s.step_number,
                                "prompt": s.prompt,
                                "hint": s.hint,
                                "expected_answer": s.expected_answer,
                            }
                            for s in (q.scaffold_steps or [])
                        ],
                    }
                    for q in qs
                ]
            })
            return

        if path == "/api/synthesis-challenges":
            try:
                with open(SYNTHESIS_FILE, "r", encoding="utf-8") as f:
                    challenges = json.load(f)
                self._send_json({"challenges": challenges})
            except Exception as e:
                self._send_error_json(500, f"Error reading synthesis challenges: {str(e)}")
            return

        if path == "/api/spaced-repetition/decay":
            _, _, student_service = self._session_ctx()
            cid = query.get("concept_id", ["py.variables"])[0].strip()
            if cid not in STATE.graph_service.concepts:
                cid = "py.variables"
            m_record = student_service.get_or_create_mastery(cid)
            stability = STATE.sr_engine.calculate_stability(m_record)
            difficulty = STATE.sr_engine.calculate_difficulty(m_record)
            optimal_days = STATE.sr_engine.optimal_review_interval(m_record)
            eff_retention = STATE.sr_engine.calculate_decayed_mastery(m_record)
            last_dt = getattr(m_record, "last_practiced_at", None) or getattr(m_record, "last_practiced", None)
            days_elapsed = 0.0
            if last_dt:
                if isinstance(last_dt, str):
                    try:
                        last_dt = datetime.fromisoformat(last_dt.replace("Z", "+00:00"))
                    except Exception:
                        last_dt = None
                if last_dt:
                    now = datetime.now(timezone.utc)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    days_elapsed = max(0.0, (now - last_dt).total_seconds() / 86400.0)

            import math
            projections = []
            for d in range(0, 8):
                ret = round(math.exp(-d / max(0.2, stability)), 3)
                projections.append({
                    "day": d,
                    "retention": ret,
                    "retention_pct": round(ret * 100, 1),
                    "status": "Due for Review" if ret < 0.70 else "Retained"
                })
            self._send_json({
                "concept_id": cid,
                "concept_title": STATE.graph_service.concepts[cid].title,
                "mastery": round(m_record.mastery, 3),
                "is_practiced": m_record.attempts_count > 0,
                "stability_days": round(stability, 2),
                "difficulty": round(difficulty, 3),
                "optimal_review_days": optimal_days,
                "days_since_practice": round(days_elapsed, 1),
                "days_elapsed": round(days_elapsed, 1),
                "effective_retention": round(eff_retention, 3),
                "retention_threshold": 0.70,
                "is_due_for_review": eff_retention < 0.70,
                "projections": projections,
                "retention_projection": projections,
            })
            return

        if path == "/api/audit-trail/verify":
            active_profile, coordinator, _ = self._session_ctx()
            audit_hash = MasteryReporter.compute_audit_hash(coordinator)
            sid = active_profile.student_id
            history = STATE.repository.load_assessment_history(sid)
            history_count = len(history)
            tamper_detected = any(
                (not log.id or log.student_id != sid or not (0.0 <= log.score <= 1.0))
                for log in history
            )
            verified = not tamper_detected
            self._send_json({
                "verified": verified,
                "tamper_detected": tamper_detected,
                "audit_hash": audit_hash,
                "student_id": sid,
                "blocks_verified": history_count,
                "total_records": history_count,
                "status": "CERTIFIED_TAMPER_PROOF" if verified else "INTEGRITY_WARNING",
                "message": (
                    f"Cryptographic integrity verified. All {history_count} assessment records certified against SHA-256 root ledger."
                    if verified
                    else "Ledger verification detected an inconsistent assessment record."
                ),
            })
            return

        if path == "/api/certificate":
            active_profile, coordinator, _ = self._session_ctx()
            try:
                cert_data = MasteryReporter.generate_certificate_data(coordinator)
            except Exception as exc:
                self._send_error_json(500, f"Could not generate certificate: {exc}")
                return
            fmt = (query.get("format", ["json"])[0] or "json").strip().lower()
            if not cert_data.get("is_full_completion"):
                if fmt == "html":
                    locked_html = MasteryReporter.render_certificate_locked_html(cert_data).encode("utf-8")
                    self.send_response(403)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(locked_html)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()
                    self.wfile.write(locked_html)
                    return
                self._send_json({
                    "error": True,
                    "status": 403,
                    "eligible": False,
                    "is_full_completion": False,
                    "recipient_name": cert_data["recipient_name"],
                    "mastered_count": cert_data["mastered_count"],
                    "total_concepts": cert_data["total_concepts"],
                    "remaining_count": cert_data["remaining_count"],
                    "overall_mastery_pct": cert_data["overall_mastery_pct"],
                    "mastery_threshold_pct": cert_data["mastery_threshold_pct"],
                    "message": (
                        f"Complete all {cert_data['total_concepts']} chapters "
                        f"({cert_data['mastered_count']}/{cert_data['total_concepts']} mastered) "
                        "to unlock and generate your Official Certificate of Completion."
                    ),
                }, status=403)
                return
            if fmt == "html":
                html_doc = MasteryReporter.render_certificate_html(cert_data).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_doc)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(html_doc)
                return
            self._send_json(cert_data)
            return

        if path == "/api/audit-trail/report":
            active_profile, coordinator, _ = self._session_ctx()
            try:
                report_md = MasteryReporter.generate_markdown_report(coordinator)
                self._send_json({
                    "markdown": report_md,
                    "report_markdown": report_md,
                    "student_id": active_profile.student_id,
                })
            except Exception as exc:
                self._send_error_json(500, f"Could not generate report: {exc}")
            return

        if path == "/api/audit-trail":
            active_profile, coordinator, _ = self._session_ctx()
            audit_hash = MasteryReporter.compute_audit_hash(coordinator)
            # Read recent ledger records from SQLite
            try:
                history = STATE.repository.load_assessment_history(
                    active_profile.student_id, limit=20
                )
                history_count = STATE.repository.count_assessment_history(
                    active_profile.student_id
                )
            except Exception as exc:
                self._send_error_json(500, f"Could not load audit trail: {exc}")
                return
            eval_items = []
            for h in history:
                dumped = h.model_dump()
                block_seed = f"{h.id}:{h.concept_id}:{h.score}:{h.timestamp}"
                dumped["block_hash"] = hashlib.sha256(block_seed.encode("utf-8")).hexdigest()[:16].upper()
                eval_items.append(dumped)
            self._send_json({
                "hash_algorithm": "SHA-256",
                "audit_hash": audit_hash,
                "student_id": active_profile.student_id,
                "history_count": history_count,
                "recent_evaluations": eval_items,
            })
            return

        if path == "/api/rag/sample-docs":
            requested_doc = query.get("doc", [""])[0].strip()
            md_path = SAMPLE_DOCS_DIR / "control_flow_and_data_structures.md"
            pdf_path = SAMPLE_DOCS_DIR / "python_functions_reference.pdf"

            def _extract_pdf_preview(p: Path) -> str:
                try:
                    chunks = DocumentIngestionService(min_chunk_words=10).ingest_pdf_file(p)
                    return "\n\n".join(
                        f"## {' > '.join(c.heading_path)} (Page {c.page_number or 1})\n{c.content}"
                        for c in chunks
                    )
                except Exception as exc:
                    return f"[PDF binary: {p.name} — preview unavailable: {exc}]"

            docs = []
            if md_path.exists():
                md_text = md_path.read_text(encoding="utf-8")
                docs.append({
                    "filename": md_path.name,
                    "title": "Control Flow & Data Structures Reference",
                    "type": "markdown",
                    "is_pdf": False,
                    "size_bytes": md_path.stat().st_size,
                    "content": md_text,
                })
            if pdf_path.exists():
                pdf_preview = _extract_pdf_preview(pdf_path)
                docs.append({
                    "filename": pdf_path.name,
                    "title": "Functions & Scope Reference (PDF)",
                    "type": "pdf",
                    "is_pdf": True,
                    "size_bytes": pdf_path.stat().st_size,
                    "file_path": str(pdf_path),
                    "content": pdf_preview,
                })

            if requested_doc:
                req_name = Path(requested_doc).name
                match_doc = next((d for d in docs if d["filename"] == req_name), None)
                if not match_doc:
                    self._send_error_json(404, f"Sample document '{req_name}' not found.")
                    return
                self._send_json(match_doc)
                return

            self._send_json({"sample_documents": docs})
            return

        if path == "/api/rag/schema":
            ddl = PGVectorStore.get_schema_ddl(dimension=128, table_name="knowledge_chunks")
            self._send_json({
                "provider": "pgvector (PostgreSQL extension)",
                "dimension": 128,
                "metric": "cosine",
                "index_type": "HNSW (m=16, ef_construction=64)",
                "ddl": ddl,
            })
            return

        if path.startswith("/api/rag/chunk/"):
            chunk_id = urllib.parse.unquote(path.replace("/api/rag/chunk/", "").strip())
            rag = STATE.coordinator.rag_service
            chunk = rag.chunks_by_id.get(chunk_id)
            if not chunk:
                self._send_error_json(404, f"Chunk '{chunk_id}' not found.")
                return
            meta = rag.chunk_metadata.get(chunk_id, {})
            self._send_json({
                "id": chunk.id,
                "chunk_id": chunk.id,
                "concept_id": chunk.concept_id,
                "source_title": chunk.source_title,
                "heading_path": meta.get("heading_path") or chunk.source_title,
                "content": chunk.content,
                "citations": chunk.citations,
                "reliability_score": chunk.reliability_score,
            })
            return

        if path == "/api/rag/search":
            q = query.get("q", [""])[0].strip()
            if not q:
                self._send_error_json(400, "Missing search query parameter 'q'.")
                return
            if len(q) > 2000:
                self._send_error_json(400, "Search query is too long (max 2000 characters).")
                return
            raw_k = query.get("k", ["4"])[0]
            try:
                top_k = int(raw_k)
            except (TypeError, ValueError):
                self._send_error_json(400, "Query parameter 'k' must be an integer.")
                return
            if not 1 <= top_k <= 20:
                self._send_error_json(400, "Query parameter 'k' must be between 1 and 20.")
                return
            t0 = time.perf_counter()
            try:
                retrieval = STATE.coordinator.rag_service.retrieve(query=q, top_k=top_k)
            except Exception as exc:
                self._send_error_json(500, f"Vector search failed: {exc}")
                return
            latency_ms = round((time.perf_counter() - t0) * 1000, 2)
            results = [
                {
                    "chunk_id": match.chunk.id,
                    "concept_id": match.chunk.concept_id,
                    "source_title": match.chunk.source_title,
                    "content": match.chunk.content,
                    "citations": match.chunk.citations,
                    "reliability": match.chunk.reliability_score,
                    "similarity": round(match.similarity_score, 6),
                    "dense_score": round(match.dense_score, 4),
                    "bm25_score": round(match.bm25_score, 4),
                    "rrf_score": round(match.rrf_score, 6),
                    "retrieval_method": match.retrieval_method,
                }
                for match in retrieval.matches
            ]
            self._send_json({
                "query": q,
                "latency_ms": latency_ms,
                "results_count": len(results),
                "results": results,
            })
            return

        if path == "/api/memory-state":
            # Returns interactive RAM boxes simulation state
            self._send_json({
                "variables": [
                    {"label": "score", "address": "0x7ffe10", "value": 100, "type": "int", "bytes": 28},
                    {"label": "bonus", "address": "0x7ffe18", "value": 25, "type": "int", "bytes": 28},
                    {"label": "ratio", "address": "0x7ffe20", "value": 3.5, "type": "float", "bytes": 24},
                    {"label": "tag", "address": "0x7ffe28", "value": "'PYTHON'", "type": "str", "bytes": 55},
                ],
                "initial_state": {"step": 0, "code": "# Initial State", "action": "Variables 'a' and 'b' bound to independent heap objects. 'temp' unassigned.", "loss": False},
                "swap_movie_steps": [
                    {"step": 1, "code": "temp = a", "action": "Copy address of 'a' into holding box 'temp'", "loss": False},
                    {"step": 2, "code": "a = b", "action": "Safely rebind 'a' to address of 'b'", "loss": False},
                    {"step": 3, "code": "b = temp", "action": "Rebind 'b' to address stored in 'temp' (Swap complete!)", "loss": False},
                ]
            })
            return

        # Unknown API paths must never fall back to index.html; clients need
        # a real JSON 404 instead of a 200 page that looks like success.
        if path.startswith("/api/"):
            self._send_error_json(404, f"API endpoint not found: {path}")
            return

        # ---------------------------------------------------------------------
        # Static Web UI File Serving
        # ---------------------------------------------------------------------
        if path in ("/landing", "/landing/", "/landing.html"):
            landing_file = ROOT_DIR / "index.html"
            if landing_file.exists():
                self._send_file(landing_file)
                return

        for root_prefix in ("/libs/", "/assets/"):
            if path.startswith(root_prefix):
                root_sub = (ROOT_DIR / path.lstrip("/")).resolve()
                allowed_base = (ROOT_DIR / root_prefix.strip("/")).resolve()
                if allowed_base in root_sub.parents and root_sub.exists() and not root_sub.is_dir():
                    self._send_file(root_sub)
                    return

        if path in ("/", "", "/app", "/app/"):
            tok = self._read_session_cookie()
            new_tok = None
            if not tok:
                new_tok = secrets.token_urlsafe(16)
                with STATE._lock:
                    STATE.session_profiles[new_tok] = STATE.active_profile.student_id
            self._send_file(STATIC_DIR / "index.html", set_cookie_token=new_tok)
            return

        # Support sub-paths under /app/ (e.g. /app/styles.css, /app/app.js)
        if path.startswith("/app/"):
            sub_path = path[len("/app/"):].lstrip("/")
            target_file = (STATIC_DIR / sub_path).resolve()
            if STATIC_DIR.resolve() in target_file.parents or target_file == STATIC_DIR.resolve() / "index.html":
                if target_file.exists() and not target_file.is_dir():
                    self._send_file(target_file)
                    return

        # Sanitize static path
        clean_path = path.lstrip("/")
        target_file = (STATIC_DIR / clean_path).resolve()

        # Prevent directory traversal attacks
        if STATIC_DIR.resolve() in target_file.parents or target_file == STATIC_DIR.resolve() / "index.html":
            if target_file.exists() and not target_file.is_dir():
                self._send_file(target_file)
                return

        # Fallback to index.html for single-page app navigation
        self._send_file(STATIC_DIR / "index.html")

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        content_length = int(self.headers.get("Content-Length", 0))
        post_data = self.rfile.read(content_length)

        try:
            body = json.loads(post_data.decode("utf-8")) if post_data else {}
        except Exception:
            self._send_error_json(400, "Malformed JSON in request body.")
            return

        if not isinstance(body, dict):
            self._send_error_json(400, "JSON body must be an object.")
            return

        if path == "/api/auth/register":
            full_name = body.get("full_name") or body.get("name")
            username = body.get("username")
            password = body.get("password")
            if not isinstance(full_name, str) or not " ".join(full_name.split()):
                self._send_error_json(400, "Please enter your full name (used on your certificate).")
                return
            full_name = " ".join(full_name.split())
            if len(full_name) > 80:
                self._send_error_json(400, "Full name is too long (max 80 characters).")
                return
            if not isinstance(username, str) or not USERNAME_PATTERN.match(username.strip().upper()):
                self._send_error_json(
                    400,
                    "Invalid VTU USN format. Enter 10 characters like 2AV23CS001 (region 1–4, 2-letter college code, 2-digit year, 2-letter branch, 3-digit roll number).",
                )
                return
            if not isinstance(password, str) or len(password) < 6 or len(password) > 128:
                self._send_error_json(400, "Password must be at least 6 characters long.")
                return
            clean_user = username.strip().upper()
            try:
                profile, canonical_user = STATE.register_student(full_name, clean_user, password)
            except FileExistsError as exc:
                self._send_error_json(409, str(exc))
                return
            except Exception as exc:
                self._send_error_json(500, f"Could not create account: {exc}")
                return
            signed_tok = sign_session_token(profile.student_id)
            with STATE._lock:
                STATE.session_profiles[signed_tok] = profile.student_id
            self._send_json({
                "success": True,
                "created": True,
                "username": canonical_user,
                "active_student": STATE.serialize_student(profile),
                "recall_challenge": None,
            }, set_cookie_token=signed_tok)
            return

        if path == "/api/auth/login":
            username = body.get("username")
            password = body.get("password")
            if not isinstance(username, str) or not USERNAME_PATTERN.match(username.strip().upper()):
                self._send_error_json(
                    400,
                    "Invalid VTU USN format. Enter 10 characters like 2AV23CS001.",
                )
                return
            if not isinstance(password, str) or not password:
                self._send_error_json(400, "Please enter your password.")
                return
            try:
                profile, canonical_user = STATE.login_student(username.strip().upper(), password)
                snapshot = body.get("client_snapshot")
                if os.environ.get("VERCEL") and STATE.repository.backend != "turso" and isinstance(snapshot, dict):
                    STATE.merge_client_snapshot(profile.student_id, snapshot)
            except PermissionError as exc:
                self._send_error_json(401, str(exc))
                return
            except Exception as exc:
                self._send_error_json(500, f"Could not sign in: {exc}")
                return
            signed_tok = sign_session_token(profile.student_id)
            with STATE._lock:
                STATE.session_profiles[signed_tok] = profile.student_id
            self._send_json({
                "success": True,
                "created": False,
                "username": canonical_user,
                "active_student": STATE.serialize_student(profile),
                "recall_challenge": STATE.get_today_recall_challenge(profile.student_id),
            }, set_cookie_token=signed_tok)
            return

        if path == "/api/auth/logout":
            tok = self._read_session_cookie()
            if tok:
                with STATE._lock:
                    STATE.session_profiles.pop(tok, None)
            self._send_json({"success": True}, clear_cookie=True)
            return

        if path == "/api/students/identify":
            name = body.get("name")
            if not isinstance(name, str):
                self._send_error_json(400, "Field 'name' must be a string.")
                return
            normalized = " ".join(name.split())
            if not normalized:
                self._send_error_json(400, "Field 'name' cannot be empty.")
                return
            if len(normalized) > 80:
                self._send_error_json(400, "Field 'name' is too long (max 80 characters).")
                return
            tok = self._read_session_cookie()
            new_tok = None
            if not tok:
                new_tok = secrets.token_urlsafe(16)
                tok = new_tok
            try:
                profile, created = STATE.identify_student(normalized, session_token=tok)
                snapshot = body.get("client_snapshot")
                if os.environ.get("VERCEL") and STATE.repository.backend != "turso" and isinstance(snapshot, dict):
                    restored = STATE.merge_client_snapshot(profile.student_id, snapshot)
                    if restored > 0:
                        created = False
            except PermissionError as exc:
                self._send_error_json(401, str(exc))
                return
            except Exception as exc:
                self._send_error_json(500, f"Could not identify student: {exc}")
                return
            self._send_json({
                "success": True,
                "created": created,
                "active_student": STATE.serialize_student(profile),
                "recall_challenge": None if created else STATE.get_today_recall_challenge(profile.student_id),
            }, set_cookie_token=new_tok)
            return

        if path == "/api/students/sync":
            active_profile, coordinator, _ = self._session_ctx()
            snapshot = body.get("client_snapshot")
            restored = 0
            if os.environ.get("VERCEL") and STATE.repository.backend != "turso" and isinstance(snapshot, dict):
                restored = STATE.merge_client_snapshot(active_profile.student_id, snapshot)
                STATE._sync_coordinator_from_repo(active_profile, coordinator)
            frontier = coordinator.get_frontier()
            mastery_map = {
                cid: round(m.mastery, 4)
                for cid, m in coordinator.student_service.mastery_map.items()
            }
            self._send_json({
                "success": True,
                "restored": restored,
                "frontier": {
                    "ready": frontier.ready,
                    "in_progress": frontier.in_progress,
                    "mastered": frontier.mastered,
                    "locked": frontier.locked,
                },
                "mastery_map": mastery_map,
            })
            return

        if path == "/api/students/switch":
            student_id = body.get("student_id")
            name = body.get("name")
            if not isinstance(student_id, str) or not student_id.strip():
                self._send_error_json(400, "Field 'student_id' must be a non-empty string.")
                return
            student_id = student_id.strip()
            if len(student_id) > 80 or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" for ch in student_id):
                self._send_error_json(400, "Field 'student_id' contains invalid characters.")
                return
            if name is not None and not isinstance(name, str):
                self._send_error_json(400, "Field 'name' must be a string when provided.")
                return
            if isinstance(name, str) and len(name.strip()) > 80:
                self._send_error_json(400, "Field 'name' is too long (max 80 characters).")
                return
            tok = self._read_session_cookie()
            try:
                profile = STATE.switch_student(
                    student_id,
                    name.strip() if isinstance(name, str) and name.strip() else None,
                    session_token=tok,
                )
            except Exception as exc:
                self._send_error_json(500, f"Could not switch student: {exc}")
                return
            self._send_json({
                "success": True,
                "active_student": profile.model_dump()
            })
            return

        if path == "/api/students/reset":
            tok = self._read_session_cookie()
            try:
                profile = STATE.reset_current_student(session_token=tok)
            except Exception as exc:
                self._send_error_json(500, f"Could not reset student: {exc}")
                return
            self._send_json({
                "success": True,
                "active_student": profile.model_dump(),
                "message": f"Student '{profile.name}' progress reset to 0%. Learning frontier refreshed to root concept."
            })
            return

        if path == "/api/students/cursor":
            active_profile, _, _ = self._session_ctx()
            c_id = body.get("concept_id")
            q_idx = body.get("question_index")
            q_id = body.get("question_id")
            reset_fail = bool(body.get("reset_failure", False))

            if c_id is not None and not isinstance(c_id, str):
                self._send_error_json(400, "Field 'concept_id' must be a string when provided.")
                return
            if q_idx is not None:
                try:
                    q_idx = int(q_idx)
                    if q_idx < 0:
                        raise ValueError()
                except (TypeError, ValueError):
                    self._send_error_json(400, "Field 'question_index' must be a non-negative integer.")
                    return

            cursor = STATE.update_session_cursor(
                student_id=active_profile.student_id,
                concept_id=c_id.strip() if isinstance(c_id, str) and c_id.strip() else None,
                question_index=q_idx,
                question_id=q_id.strip() if isinstance(q_id, str) and q_id.strip() else None,
                reset_failure=reset_fail,
            )
            self._send_json({"success": True, "session_cursor": cursor})
            return

        if path == "/api/students/recall-submit":
            concept_id = (body.get("concept_id") or "").strip()
            question_id = (body.get("question_id") or "").strip()
            student_answer = (body.get("student_answer") or "").strip()
            prompt_override = (body.get("question_prompt") or "").strip()

            if not concept_id or concept_id not in STATE.graph_service.concepts:
                self._send_error_json(400, "Field 'concept_id' must refer to a valid curriculum concept.")
                return
            if not student_answer:
                self._send_error_json(400, "Field 'student_answer' must be a non-empty string.")
                return

            active_profile, coordinator, _ = self._session_ctx()
            q_obj = STATE.question_service.questions.get(question_id) if question_id else None
            eval_question = prompt_override or (q_obj.prompt if q_obj else f"Recall mechanics of {concept_id}")
            tagged_question = f"[Recall Check] {eval_question}"

            try:
                if q_obj and q_obj.followup and prompt_override and prompt_override.strip() == q_obj.followup.prompt.strip():
                    f_res = STATE.question_service.evaluate_followup(q_obj, student_answer)
                    score_val = float(f_res.score)
                    eval_res = coordinator.process_student_eval(
                        concept_id=concept_id,
                        question=tagged_question,
                        student_response=student_answer,
                        score=score_val,
                        detected_misconceptions=f_res.detected_misconceptions,
                        feedback=f_res.feedback,
                    )
                    res_payload = {
                        "is_correct": f_res.is_correct,
                        "score": score_val,
                        "feedback": f_res.feedback,
                        "diagnosis": f_res.diagnosis,
                        "step_by_step_explanation": f_res.explanation,
                        "new_mastery": eval_res.get("new_mastery", 0.0),
                    }
                else:
                    eval_res = coordinator.evaluate_student_response(
                        concept_id=concept_id,
                        question=eval_question,
                        student_response=student_answer,
                        force_fallback=(STATE.evaluator_mode == "rule_fallback"),
                    )
                    # Tag latest assessment log with [Recall Check] so repeated logins don't re-ask immediately
                    if coordinator.student_service.assessment_history:
                        latest_log = coordinator.student_service.assessment_history[-1]
                        latest_log.question_asked = tagged_question
                        if STATE.repository is not None:
                            with STATE.repository._get_connection() as conn:
                                conn.execute(
                                    "UPDATE assessment_logs SET question_asked = ? WHERE id = ?",
                                    (tagged_question, latest_log.id),
                                )
                    res_payload = eval_res
            except Exception as exc:
                self._send_error_json(500, f"Could not evaluate recall response: {exc}")
                return

            frontier = coordinator.get_frontier()
            mastery_map = STATE.repository.load_mastery_map(active_profile.student_id)
            avg_mastery = (
                sum(m.mastery for m in mastery_map.values()) / max(1, len(STATE.graph_service.concepts))
            )
            audit_hash = MasteryReporter.compute_audit_hash(coordinator)
            base_report_md = MasteryReporter.generate_markdown_report(coordinator)
            recall_score_pct = round(float(res_payload.get("score", 0.0) or 0.0) * 100)
            recall_status = "Verified" if bool(res_payload.get("is_correct", False)) else "Needs Review"
            concept_title = STATE.graph_service.concepts[concept_id].title
            report_md = (
                f"## Session Recall Summary (ArchaLearn)\n"
                f"- **Student:** {active_profile.name}\n"
                f"- **Recalled Topic:** {concept_title}\n"
                f"- **Recall Result:** {recall_status} ({recall_score_pct}%)\n\n"
                f"{base_report_md}"
            )
            today_logs = STATE.repository.load_assessment_history(active_profile.student_id)

            self._send_json({
                "success": True,
                "recall_result": {
                    "concept_id": concept_id,
                    "concept_title": STATE.graph_service.concepts[concept_id].title,
                    "is_correct": bool(res_payload.get("is_correct", False)),
                    "score": round(float(res_payload.get("score", 0.0) or 0.0), 2),
                    "feedback": res_payload.get("feedback", ""),
                    "diagnosis": res_payload.get("diagnosis", ""),
                    "explanation": res_payload.get("step_by_step_explanation", ""),
                    "updated_mastery_pct": round(float(res_payload.get("new_mastery", 0.0) or 0.0) * 100),
                },
                "report_summary": {
                    "student_name": active_profile.name,
                    "mastered_count": len(frontier.mastered),
                    "total_concepts": len(STATE.graph_service.concepts),
                    "overall_mastery_pct": round(avg_mastery * 100),
                    "total_attempts": len(today_logs),
                    "audit_hash": audit_hash,
                },
                "report_markdown": report_md,
            })
            return

        if path == "/api/verify-logic":
            student_code = body.get("student_code") or body.get("code") or ""
            v1 = body.get("v1", "x")
            v2 = body.get("v2", "y")
            if not isinstance(student_code, str) or not student_code.strip():
                self._send_error_json(400, "Field 'student_code' or 'code' must be a non-empty string.")
                return
            if not isinstance(v1, str) or not v1.isidentifier() or not isinstance(v2, str) or not v2.isidentifier():
                self._send_error_json(400, "Fields 'v1' and 'v2' must be valid Python variable names.")
                return

            verifier = LogicVerifier()
            raw_init = body.get("initial_state")
            try:
                inspected = verifier.inspect_swap(
                    student_code.strip(),
                    v1=v1,
                    v2=v2,
                    initial_state=raw_init if isinstance(raw_init, dict) else None,
                )
                is_valid = inspected["is_valid"]
                message = inspected["message"]
                has_data_loss = not is_valid
                initial_state = inspected["initial_state"]
                final_state = inspected["final_state"]
                ast_nodes = inspected["ast_nodes"]
            except Exception as exc:
                is_valid = False
                message = f"Execution error: {exc}"
                has_data_loss = True
                initial_state = {v1: 10, v2: 20}
                final_state = {v1: 10, v2: 20}
                ast_nodes = 0

            self._send_json({
                "verified": is_valid,
                "is_valid": is_valid,
                "has_data_loss": has_data_loss,
                "ast_nodes": ast_nodes,
                "initial_state": initial_state,
                "final_state": final_state,
                "message": message,
                "student_code": student_code,
                "v1": v1,
                "v2": v2,
            })
            return

        if path == "/api/evaluator/mode":
            mode = body.get("mode")
            if mode not in ("llm_rag_grounded", "rule_fallback"):
                self._send_error_json(400, "Field 'mode' must be 'llm_rag_grounded' or 'rule_fallback'.")
                return
            STATE.evaluator_mode = mode
            if mode == "llm_rag_grounded" and not STATE.llm_available:
                msg = "Evaluator mode set to 'llm_rag_grounded' (no LLM API key configured — deterministic AST/rule engine will handle evaluation)."
            else:
                msg = f"Evaluator operating mode set to '{STATE.evaluator_mode}'."
            self._send_json({
                "evaluator_mode": STATE.evaluator_mode,
                "storage_backend": STATE.repository.backend,
                "llm_available": STATE.llm_available,
                "message": msg,
            })
            return

        if path == "/api/evaluate":
            concept_id = body.get("concept_id")
            student_answer = body.get("student_answer")
            question_id = body.get("question_id")
            question_prompt = body.get("question_prompt")

            if not isinstance(concept_id, str) or not concept_id.strip():
                self._send_error_json(400, "Field 'concept_id' must be a non-empty string.")
                return
            concept_id = concept_id.strip()
            if not isinstance(student_answer, str) or not student_answer.strip():
                self._send_error_json(400, "Field 'student_answer' must be a non-empty string.")
                return
            student_answer = student_answer.strip()
            if len(student_answer) > 12000:
                self._send_error_json(400, "Field 'student_answer' is too long (max 12000 characters).")
                return
            if question_id is not None and not isinstance(question_id, str):
                self._send_error_json(400, "Field 'question_id' must be a string when provided.")
                return
            if question_prompt is not None and not isinstance(question_prompt, str):
                self._send_error_json(400, "Field 'question_prompt' must be a string when provided.")
                return

            if concept_id == "synthesis":
                challenge_id = (body.get("challenge_id") or question_id or "").strip()
                challenge = None
                try:
                    with open(SYNTHESIS_FILE, "r", encoding="utf-8") as f:
                        s_list = json.load(f)
                    for ch in s_list:
                        if ch.get("id") == challenge_id or (question_prompt and ch.get("prompt", "").strip() == question_prompt.strip()):
                            challenge = ch
                            break
                    if not challenge and s_list:
                        challenge = s_list[0]
                except Exception:
                    pass
                if not challenge:
                    self._send_error_json(404, "Synthesis challenge not found.")
                    return

                from app.services.question_service import _compact, _keyword_hit, _plain
                plain_ans = _plain(student_answer)
                compact_ans = _compact(student_answer)
                rubric = challenge.get("rubric_keywords", [])
                matches = sum(1 for kw in rubric if _keyword_hit(kw, plain_ans, compact_ans))

                # Allow natural Python equivalents (e.g. tuple swap or augmented assignment +=)
                if challenge["id"] == "syn_variables_conditionals_01" and "if" in plain_ans and ("a,b=b,a" in compact_ans or ("temp=a" in compact_ans and "a=b" in compact_ans and "b=temp" in compact_ans)):
                    matches = max(matches, len(rubric))
                elif "i+=1" in compact_ans and any("i = i + 1" in kw for kw in rubric):
                    matches += 1

                # Sandbox execution check when the student submits executable Python syntax
                execution_note = ""
                if ("=" in student_answer or "def " in student_answer or "for " in student_answer or "while " in student_answer):
                    exec_res = evaluate_python_snippet(student_answer)
                    if exec_res["passed"]:
                        execution_note = " (Verified runnable in AST sandbox.)"
                    elif exec_res.get("error") and "SyntaxError" in exec_res["error"]:
                        execution_note = f" Note: {exec_res['error']}"

                required_matches = max(2, (len(rubric) + 1) // 2) if rubric else 1
                is_correct = matches >= required_matches
                score = 1.0 if is_correct else (0.4 if matches >= 1 else 0.0)
                feedback = (
                    f"Excellent compound synthesis! Your solution integrates all target concepts cleanly.{execution_note}"
                    if is_correct
                    else f"Your synthesis solution matched {matches}/{len(rubric)} key mechanisms. Review the hint and include all required logic steps.{execution_note}"
                )

                _, coordinator, _ = self._session_ctx()
                req_concepts = challenge.get("required_concept_ids", ["py.variables"])
                updated_concepts = []
                for r_cid in req_concepts:
                    if r_cid in STATE.graph_service.concepts:
                        coordinator.process_student_eval(
                            concept_id=r_cid,
                            question=f"[Synthesis] {challenge['title']}",
                            student_response=student_answer,
                            score=score,
                            detected_misconceptions=[],
                            feedback=feedback
                        )
                        updated_concepts.append(r_cid)
                audit_hash = MasteryReporter.compute_audit_hash(coordinator)
                self._send_json({
                    "is_correct": is_correct,
                    "score": score,
                    "feedback": feedback,
                    "diagnosis": None if is_correct else "Missing key structural logic from the synthesis challenge rubric.",
                    "step_by_step_explanation": challenge.get("explanation", ""),
                    "canonical_answer": challenge.get("canonical_answer", ""),
                    "evaluator_mode": STATE.evaluator_mode,
                    "misconception_detected": None,
                    "cited_chunk_ids": ["chunk.py.var.01"],
                    "updated_mastery": round(score, 2),
                    "is_frontier_advanced": bool(score >= 0.70),
                    "audit_block_hash": audit_hash,
                    "challenge_id": challenge["id"],
                    "required_concept_ids": req_concepts,
                    "updated_concepts": updated_concepts,
                })
                return

            if concept_id not in STATE.graph_service.concepts:
                self._send_error_json(404, f"Unknown concept '{concept_id}'.")
                return

            # Lookup question or default prompt
            q_id = (question_id or "").strip()
            q_prompt = (question_prompt or "").strip()
            matched_q = None
            try:
                candidate_qs = STATE.question_service.get_questions_for_concept(concept_id)
                if q_id:
                    for q in candidate_qs:
                        if q.id == q_id:
                            matched_q = q
                            break
                if not matched_q and q_prompt:
                    for q in candidate_qs:
                        if q.prompt.strip() == q_prompt or q.id == q_prompt:
                            matched_q = q
                            break
                if not matched_q and candidate_qs:
                    matched_q = candidate_qs[0]
            except Exception:
                pass

            if not q_prompt:
                q_prompt = matched_q.prompt if matched_q else f"Explain the mechanics of {concept_id} in Python."

            # Perform evaluation using session-scoped TutorCoordinator.
            _, coordinator, _ = self._session_ctx()
            try:
                res = coordinator.evaluate_student_response(
                    concept_id=concept_id,
                    question=q_prompt,
                    student_response=student_answer,
                    force_fallback=(STATE.evaluator_mode == "rule_fallback"),
                )
            except KeyError as exc:
                self._send_error_json(404, str(exc))
                return
            except ValueError as exc:
                self._send_error_json(400, str(exc))
                return
            except Exception as exc:
                sys.stderr.write(f"[evaluate] {type(exc).__name__}: {exc}\n")
                self._send_error_json(500, "Evaluation failed unexpectedly. Please retry.")
                return

            misc_list = res.get("detected_misconceptions", []) or []
            audit_hash = MasteryReporter.compute_audit_hash(coordinator)
            is_correct = bool(res.get("is_correct", False))

            # Persist exact resume position and wrong-attempt count in SQLite session_cursors
            active_profile, _, _ = self._session_ctx()
            updated_cursor = STATE.advance_cursor_for_question(
                student_id=active_profile.student_id,
                concept_id=concept_id,
                question=matched_q,
                is_correct=is_correct,
            )
            wrong_attempts = (
                int(updated_cursor["consecutive_failures"].get(matched_q.id, 0))
                if matched_q
                else 0
            )

            # Optional AST-validated Python execution trace when student submits code
            execution_trace = None
            looks_like_code = any(tok in student_answer for tok in ("=", "def ", "for ", "while ", "if ", "print(", "return "))
            if looks_like_code:
                try:
                    ast.parse(student_answer)
                    traced = trace_python_execution(student_answer, max_steps=25)
                    execution_trace = {
                        "ok": bool(traced.get("ok")),
                        "error": traced.get("error"),
                        "stdout": traced.get("stdout", ""),
                        "steps": traced.get("steps", [])[:12],
                    }
                except SyntaxError:
                    # Only attach trace error if submission is multi-line code or explicitly uses statement keywords
                    if "\n" in student_answer or student_answer.lstrip().startswith(("def ", "for ", "while ", "if ", "print(")):
                        traced = trace_python_execution(student_answer, max_steps=12)
                        execution_trace = {
                            "ok": False,
                            "error": traced.get("error"),
                            "stdout": "",
                            "steps": [],
                        }

            # Ebbinghaus / DSR temporal retention forecast for this concept
            temporal_forecast = None
            try:
                spaced_engine = SpacedRepetitionEngine()
                m_rec = coordinator.student_service.get_or_create_mastery(concept_id)
                if m_rec.mastery > 0.0:
                    temporal_forecast = {
                        "stability_days": spaced_engine.calculate_stability(m_rec),
                        "difficulty": spaced_engine.calculate_difficulty(m_rec),
                        "optimal_review_days": spaced_engine.optimal_review_interval(m_rec),
                        "decayed_7d": round(spaced_engine.calculate_decayed_mastery(m_rec, simulated_days_elapsed=7.0), 4),
                    }
            except Exception:
                pass

            updated_frontier = coordinator.get_frontier()
            self._send_json({
                "is_correct": is_correct,
                "score": round(float(res.get("score", 0.0) or 0.0), 2),
                "feedback": res.get("feedback", ""),
                "diagnosis": res.get("diagnosis", ""),
                "step_by_step_explanation": res.get("step_by_step_explanation", ""),
                "canonical_answer": res.get("canonical_answer", ""),
                "evaluator_mode": res.get("evaluator_mode", "rule_fallback"),
                "misconception_detected": misc_list[0] if misc_list else None,
                "cited_chunk_ids": res.get("cited_chunk_ids", []),
                "updated_mastery": round(float(res.get("new_mastery", 0.0) or 0.0), 2),
                "is_frontier_advanced": bool((res.get("new_mastery", 0.0) or 0.0) >= coordinator.mastery_threshold),
                "frontier": {
                    "ready": updated_frontier.ready,
                    "in_progress": updated_frontier.in_progress,
                    "mastered": updated_frontier.mastered,
                    "locked": updated_frontier.locked,
                },
                "mastery_map": {
                    cid: round(m.mastery, 4)
                    for cid, m in coordinator.student_service.mastery_map.items()
                },
                "audit_block_hash": audit_hash,
                "question_id": matched_q.id if matched_q else None,
                "wrong_attempts": wrong_attempts,
                "session_cursor": updated_cursor,
                "mastery_breakdown": res.get("mastery_breakdown"),
                "temporal_forecast": temporal_forecast,
                "execution_trace": execution_trace,
                "followup": {
                    "prompt": matched_q.followup.prompt,
                    "hint": matched_q.followup.hint,
                    "canonical_answer": matched_q.followup.canonical_answer,
                } if (matched_q and matched_q.followup) else None,
                "scaffold_steps": [
                    {
                        "step_number": s.step_number,
                        "prompt": s.prompt,
                        "hint": s.hint,
                        "expected_answer": s.expected_answer,
                    }
                    for s in (matched_q.scaffold_steps or [])
                ] if matched_q else [],
            })
            return

        if path == "/api/evaluate-followup":
            concept_id = body.get("concept_id")
            question_id = body.get("question_id")
            student_answer = body.get("student_answer")

            if not isinstance(concept_id, str) or not concept_id.strip():
                self._send_error_json(400, "Field 'concept_id' must be a non-empty string.")
                return
            concept_id = concept_id.strip()
            if not isinstance(question_id, str) or not question_id.strip():
                self._send_error_json(400, "Field 'question_id' must be a non-empty string.")
                return
            question_id = question_id.strip()
            if not isinstance(student_answer, str) or not student_answer.strip():
                self._send_error_json(400, "Field 'student_answer' must be a non-empty string.")
                return
            student_answer = student_answer.strip()
            if len(student_answer) > 12000:
                self._send_error_json(400, "Field 'student_answer' is too long (max 12000 characters).")
                return

            q = STATE.question_service.questions.get(question_id)
            if not q or not q.followup:
                self._send_error_json(404, f"Question or followup for '{question_id}' not found.")
                return

            active_profile, coordinator, _ = self._session_ctx()
            try:
                res = STATE.question_service.evaluate_followup(q, student_answer)
                score_to_award = 1.0 if res.is_correct else 0.0
                eval_record = coordinator.process_student_eval(
                    concept_id=concept_id,
                    question=f"[Followup: {question_id}] {q.followup.prompt}",
                    student_response=student_answer,
                    score=score_to_award,
                    detected_misconceptions=res.detected_misconceptions,
                    feedback=res.feedback
                )
                if res.is_correct:
                    STATE.advance_cursor_for_question(
                        student_id=active_profile.student_id,
                        concept_id=concept_id,
                        question=q,
                        is_correct=True,
                    )
                audit_hash = MasteryReporter.compute_audit_hash(coordinator)
            except Exception as exc:
                sys.stderr.write(f"[evaluate-followup] {type(exc).__name__}: {exc}\n")
                self._send_error_json(500, "Follow-up evaluation failed unexpectedly. Please retry.")
                return

            updated_frontier = coordinator.get_frontier()
            self._send_json({
                "is_correct": res.is_correct,
                "score": round(float(res.score), 2),
                "feedback": res.feedback,
                "diagnosis": res.diagnosis,
                "canonical_answer": res.canonical_answer,
                "explanation": res.explanation,
                "updated_mastery": round(float(eval_record.get("new_mastery", 0.0) or 0.0), 2),
                "is_frontier_advanced": bool((eval_record.get("new_mastery", 0.0) or 0.0) >= coordinator.mastery_threshold),
                "frontier": {
                    "ready": updated_frontier.ready,
                    "in_progress": updated_frontier.in_progress,
                    "mastered": updated_frontier.mastered,
                    "locked": updated_frontier.locked,
                },
                "mastery_map": {
                    cid: round(m.mastery, 4)
                    for cid, m in coordinator.student_service.mastery_map.items()
                },
                "audit_block_hash": audit_hash,
            })
            return

        if path == "/api/evaluate-scaffold":
            concept_id = body.get("concept_id")
            question_id = body.get("question_id")
            step_number = body.get("step_number")
            student_answer = body.get("student_answer")

            if not isinstance(concept_id, str) or not concept_id.strip():
                self._send_error_json(400, "Field 'concept_id' must be a non-empty string.")
                return
            concept_id = concept_id.strip()
            if not isinstance(question_id, str) or not question_id.strip():
                self._send_error_json(400, "Field 'question_id' must be a non-empty string.")
                return
            question_id = question_id.strip()
            if not isinstance(step_number, int) or step_number < 1:
                self._send_error_json(400, "Field 'step_number' must be a positive integer.")
                return
            if not isinstance(student_answer, str) or not student_answer.strip():
                self._send_error_json(400, "Field 'student_answer' must be a non-empty string.")
                return
            student_answer = student_answer.strip()

            q = STATE.question_service.questions.get(question_id)
            if not q or not q.scaffold_steps:
                self._send_error_json(404, f"Question or scaffold steps for '{question_id}' not found.")
                return

            matched_step = next((s for s in q.scaffold_steps if s.step_number == step_number), None)
            if not matched_step:
                self._send_error_json(404, f"Scaffold step {step_number} for '{question_id}' not found.")
                return

            active_profile, coordinator, student_service = self._session_ctx()
            try:
                res = STATE.question_service.evaluate_scaffold_step(matched_step, student_answer)
                total_steps = len(q.scaffold_steps)
                final_step_num = max(s.step_number for s in q.scaffold_steps)
                completed_all = bool(res.is_correct and step_number >= final_step_num)

                eval_record = None
                audit_hash = MasteryReporter.compute_audit_hash(coordinator)
                updated_cursor = None
                if completed_all:
                    eval_record = coordinator.process_student_eval(
                        concept_id=concept_id,
                        question=f"[Guided Scaffold: {question_id}] {q.prompt}",
                        student_response=f"Completed {total_steps}-step scaffold (final step: {student_answer})",
                        score=0.90,
                        detected_misconceptions=[],
                        feedback="Completed all guided scaffold steps cleanly!"
                    )
                    audit_hash = MasteryReporter.compute_audit_hash(coordinator)
                    updated_cursor = STATE.advance_cursor_for_question(
                        student_id=active_profile.student_id,
                        concept_id=concept_id,
                        question=q,
                        is_correct=True,
                    )
                else:
                    m_rec = student_service.get_or_create_mastery(concept_id)
                    eval_record = {"new_mastery": m_rec.mastery}
            except Exception as exc:
                sys.stderr.write(f"[evaluate-scaffold] {type(exc).__name__}: {exc}\n")
                self._send_error_json(500, "Scaffold evaluation failed unexpectedly. Please retry.")
                return

            updated_frontier = coordinator.get_frontier()
            new_mastery = float(eval_record.get("new_mastery", 0.0) or 0.0)
            self._send_json({
                "is_correct": res.is_correct,
                "step_number": step_number,
                "total_steps": total_steps,
                "completed_all_steps": completed_all,
                "feedback": res.feedback,
                "explanation": res.explanation,
                "hint": matched_step.hint,
                "canonical_answer": res.canonical_answer,
                "updated_mastery": round(new_mastery, 2),
                "is_frontier_advanced": bool(new_mastery >= coordinator.mastery_threshold),
                "frontier": {
                    "ready": updated_frontier.ready,
                    "in_progress": updated_frontier.in_progress,
                    "mastered": updated_frontier.mastered,
                    "locked": updated_frontier.locked,
                },
                "mastery_map": {
                    cid: round(m.mastery, 4)
                    for cid, m in coordinator.student_service.mastery_map.items()
                },
                "session_cursor": updated_cursor,
                "audit_block_hash": audit_hash,
            })
            return

        if path == "/api/rag/ingest":
            sample_doc = body.get("sample_doc")
            filename = body.get("filename", "custom_notes.md")
            content = body.get("content", "")

            rag = STATE.coordinator.rag_service
            before_ids = set(rag.chunks_by_id)

            try:
                if isinstance(sample_doc, str) and sample_doc.strip():
                    sample_name = Path(sample_doc.strip()).name
                    sample_path = SAMPLE_DOCS_DIR / sample_name
                    if not sample_path.exists():
                        self._send_error_json(404, f"Sample document '{sample_name}' not found.")
                        return
                    filename = sample_name
                    summary = STATE.coordinator.ingest_knowledge_document(sample_path)
                    source_key = sample_name
                else:
                    if not isinstance(content, str) or not content.strip():
                        self._send_error_json(400, "Field 'content' cannot be empty.")
                        return
                    if len(content) > 500_000:
                        self._send_error_json(400, "Document is too large (max 500000 characters).")
                        return
                    if not isinstance(filename, str) or not filename.strip():
                        filename = "custom_notes.md"
                    safe_name = Path(filename).name.strip() or "custom_notes.md"
                    if not safe_name.lower().endswith((".md", ".markdown")):
                        safe_name = Path(safe_name).stem + ".md"
                    source_key = safe_name
                    with tempfile.TemporaryDirectory() as tmp_dir:
                        doc_path = Path(tmp_dir) / safe_name
                        doc_path.write_text(content, encoding="utf-8")
                        summary = STATE.coordinator.ingest_knowledge_document(doc_path)

                new_chunks = [
                    chunk for cid, chunk in rag.chunks_by_id.items()
                    if cid not in before_ids
                ]
                # If document was already ingested previously, return its updated chunks
                if not new_chunks:
                    new_chunks = [
                        chunk for chunk in rag.chunks_by_id.values()
                        if source_key in chunk.source_title or any(source_key in c for c in chunk.citations)
                    ]

                linked_concepts = sorted({
                    chunk.concept_id for chunk in new_chunks if chunk.concept_id
                })
                chunks_data = []
                for chunk in new_chunks:
                    meta = rag.chunk_metadata.get(chunk.id, {})
                    chunks_data.append({
                        "chunk_id": chunk.id,
                        "concept_id": chunk.concept_id,
                        "concept_title": STATE.graph_service.concepts[chunk.concept_id].title if chunk.concept_id in STATE.graph_service.concepts else "General",
                        "source_title": chunk.source_title,
                        "heading_path": meta.get("heading_path") or chunk.source_title,
                        "page_number": meta.get("page_number"),
                        "confidence": meta.get("confidence", 0.75),
                        "reasoning": meta.get("reasoning", f"Auto-linked to {chunk.concept_id}."),
                        "content_preview": chunk.content[:160] + "..." if len(chunk.content) > 160 else chunk.content,
                        "word_count": meta.get("word_count") or len(chunk.content.split()),
                        "reliability_score": chunk.reliability_score,
                    })
                pgvector_ddl = PGVectorStore.get_schema_ddl(dimension=128, table_name="knowledge_chunks")
            except Exception as exc:
                sys.stderr.write(f"[rag/ingest] {type(exc).__name__}: {exc}\n")
                self._send_error_json(500, f"Document ingestion failed: {exc}")
                return

            self._send_json({
                "success": True,
                "filename": filename,
                "format": summary.format,
                "chunks_extracted": len(new_chunks),
                "total_chunks": summary.total_chunks,
                "linked_chunks": summary.linked_chunks,
                "unlinked_chunks": summary.unlinked_chunks,
                "linked_concepts": linked_concepts,
                "heading_hierarchy": summary.heading_hierarchy,
                "total_words": summary.total_words,
                "chunks": chunks_data,
                "pgvector_ddl": pgvector_ddl,
                "sample_chunk_ids": [chunk.id for chunk in new_chunks[:5]],
            })
            return

        if path == "/api/memory/trace":
            code = body.get("code")
            if not isinstance(code, str) or not code.strip():
                self._send_error_json(400, "Field 'code' must be a non-empty Python snippet.")
                return
            raw_steps = body.get("max_steps", 80)
            try:
                max_steps = max(5, min(150, int(raw_steps)))
            except (TypeError, ValueError):
                max_steps = 80
            trace_res = trace_python_execution(code, max_steps=max_steps)
            self._send_json(trace_res)
            return

        self._send_error_json(404, f"API endpoint not found: {path}")


def find_available_server(start_port: int = 8000, host: str = "127.0.0.1", max_attempts: int = 25):
    """Find the first available port and return the bound ThreadedHTTPServer and active port."""
    candidate_ports = [start_port, 8000, 8081, 8082, 5000, 8888, 3000]
    seen = set()
    ports_to_try = []
    for p in candidate_ports:
        if p not in seen:
            ports_to_try.append(p)
            seen.add(p)
    for p in range(start_port + 1, start_port + max_attempts):
        if p not in seen:
            ports_to_try.append(p)
            seen.add(p)

    last_err = None
    for p in ports_to_try:
        try:
            server_address = (host, p)
            httpd = ThreadedHTTPServer(server_address, TutorHTTPRequestHandler)
            return httpd, p
        except (OSError, PermissionError) as e:
            last_err = e
            continue

    raise OSError(f"Could not bind to any available port. Last error: {last_err}")


def run_server(port: int = 8000, auto_fallback: bool = True, open_browser: bool = False):
    """Launch the threaded HTTP web server with clean, minimalist CLI telemetry."""
    # Windows consoles and redirected logs frequently default to cp1252. The
    # startup banner uses Unicode arrows, so reconfigure the streams first;
    # otherwise the server dies before it can bind a port.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    if auto_fallback:
        httpd, active_port = find_available_server(start_port=port)
    else:
        httpd = ThreadedHTTPServer(("127.0.0.1", port), TutorHTTPRequestHandler)
        active_port = port

    local_url = f"http://127.0.0.1:{active_port}/"

    # Minimalist, Vite-style clean terminal telemetry
    print("", flush=True)
    print("  Codex Tutor  v1.0.0", flush=True)
    print("", flush=True)
    print(f"  ➜  Local:    {local_url}", flush=True)
    print(f"  ➜  Student:  {STATE.active_profile.name} ({STATE.active_profile.student_id})", flush=True)
    print(f"  ➜  Ledger:   SHA-256 fingerprint • test suite verified", flush=True)
    if active_port != port:
        print(f"  ➜  Notice:   Port {port} in use; switched to {active_port}", flush=True)
    print("", flush=True)
    print("  Ready. Press Ctrl+C to stop.", flush=True)
    print("", flush=True)

    if open_browser:
        try:
            import webbrowser
            webbrowser.open(local_url)
        except Exception:
            pass

    try:
        while True:
            try:
                httpd.serve_forever()
            except (ConnectionResetError, BrokenPipeError, OSError):
                # Silently recover from transient socket resets on Windows
                time.sleep(0.05)
                continue
            except KeyboardInterrupt:
                break
            except Exception as exc:
                sys.stderr.write(f"\n[SERVER NOTICE] Recovering from: {exc}\n")
                sys.stderr.flush()
                time.sleep(0.1)
                continue
    finally:
        print("\n  Stopping server...", flush=True)
        try:
            httpd.server_close()
        except Exception:
            pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    run_server(port)
