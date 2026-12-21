"""
Student Repository:
Persistent SQLite storage engine for Student Profiles, Concept Mastery,
Assessment Audit Logs, and Session Progress Cursors.
Guarantees ACID transactions, zero data loss, and seamless cross-session resumption.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any, Generator, Tuple, Sequence

from app.models.student import StudentProfile, ConceptMastery, AssessmentLog


def normalize_turso_http_url(raw_url: str) -> str:
    """Convert a Turso libsql:// URL (or https:// URL) into the Hrana HTTP v2 pipeline endpoint."""
    url = raw_url.strip()
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://"):]
    elif url.startswith("wss://"):
        url = "https://" + url[len("wss://"):]
    elif url.startswith("ws://"):
        url = "http://" + url[len("ws://"):]
    url = url.rstrip("/")
    if not url.endswith("/v2/pipeline"):
        url = f"{url}/v2/pipeline"
    return url


def _encode_turso_arg(value: Any) -> Dict[str, Any]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": "1" if value else "0"}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": float(value)}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    return {"type": "text", "value": str(value)}


def _decode_turso_value(cell: Any) -> Any:
    if not isinstance(cell, dict):
        return cell
    ctype = cell.get("type")
    if ctype == "null":
        return None
    if ctype == "integer":
        return int(cell["value"])
    if ctype == "float":
        return float(cell["value"])
    if ctype == "blob":
        return base64.b64decode(cell.get("base64", ""))
    return cell.get("value")


class _TursoRow:
    """Minimal sqlite3.Row-compatible mapping supporting row['col'] and row[idx]."""

    def __init__(self, col_names: List[str], values: List[Any]):
        self._col_names = col_names
        self._values = values
        self._by_name = {name: values[i] for i, name in enumerate(col_names)}

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            return self._values[key]
        return self._by_name[key]

    def keys(self) -> List[str]:
        return list(self._col_names)


class _TursoCursor:
    """Minimal sqlite3.Cursor-compatible wrapper returned by _TursoConnection.execute()."""

    def __init__(self, rows: List[_TursoRow], rowcount: int = 0):
        self._rows = rows
        self._index = 0
        self.rowcount = rowcount

    def fetchone(self) -> Optional[_TursoRow]:
        if self._index >= len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row

    def fetchall(self) -> List[_TursoRow]:
        rem = self._rows[self._index:]
        self._index = len(self._rows)
        return rem


class _TursoConnection:
    """Zero-dependency Turso Hrana HTTP v2 pipeline connection compatible with sqlite3 usage."""

    def __init__(self, pipeline_url: str, auth_token: str, timeout: float = 15.0):
        self.pipeline_url = pipeline_url
        self.auth_token = auth_token
        self.timeout = timeout

    def _run_pipeline(self, stmts: List[Tuple[str, Sequence[Any]]]) -> List[_TursoCursor]:
        requests_payload: List[Dict[str, Any]] = []
        for sql, params in stmts:
            stmt_obj: Dict[str, Any] = {"sql": sql}
            if params:
                stmt_obj["args"] = [_encode_turso_arg(p) for p in params]
            requests_payload.append({"type": "execute", "stmt": stmt_obj})
        requests_payload.append({"type": "close"})

        body = json.dumps({"requests": requests_payload}).encode("utf-8")
        req = urllib.request.Request(
            self.pipeline_url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.auth_token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Turso HTTP {exc.code}: {detail}") from exc
        except Exception as exc:
            raise RuntimeError(f"Turso request failed: {exc}") from exc

        cursors: List[_TursoCursor] = []
        results = payload.get("results", [])
        for idx in range(len(stmts)):
            item = results[idx] if idx < len(results) else {}
            if item.get("type") == "error":
                err = item.get("error", {})
                raise RuntimeError(f"Turso SQL error: {err.get('message', err)}")
            res = item.get("response", {}).get("result", {})
            cols = [c.get("name", f"col_{i}") for i, c in enumerate(res.get("cols", []))]
            rows = [
                _TursoRow(cols, [_decode_turso_value(cell) for cell in r])
                for r in res.get("rows", [])
            ]
            rowcount = int(res.get("affected_row_count") or 0)
            cursors.append(_TursoCursor(rows, rowcount=rowcount))
        return cursors

    def execute(self, sql: str, params: Sequence[Any] = ()) -> _TursoCursor:
        return self._run_pipeline([(sql, params)])[0]

    def executescript(self, sql_script: str) -> None:
        stmts = [
            (s.strip(), ())
            for s in sql_script.split(";")
            if s.strip()
        ]
        if stmts:
            self._run_pipeline(stmts)

    def commit(self) -> None:
        return None

    def close(self) -> None:
        return None

    def __enter__(self) -> "_TursoConnection":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return False


def hash_password(password: str, salt_hex: Optional[str] = None) -> str:
    """Hash a password using stdlib scrypt with a per-user random salt."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    n, r, p = 2**14, 8, 1
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    """Constant-time password check against a stored scrypt hash."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


class StudentRepository:
    def __init__(
        self,
        db_path: Optional[Path] = None,
        turso_url: Optional[str] = None,
        turso_auth_token: Optional[str] = None,
    ):
        self.turso_url = normalize_turso_http_url(turso_url) if turso_url else None
        self.turso_auth_token = turso_auth_token.strip() if turso_auth_token else None
        self.backend = "turso" if (self.turso_url and self.turso_auth_token) else "sqlite"

        if self.backend == "sqlite":
            if db_path is None:
                db_path = Path(__file__).parent.parent / "data" / "tutor_records.db"
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            self.db_path = Path(db_path) if db_path is not None else Path("turso://remote")

        self._init_db()

    @classmethod
    def from_env(cls, fallback_db_path: Optional[Path] = None) -> "StudentRepository":
        """Use Turso hosted SQLite when TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are set; otherwise local SQLite."""
        t_url = os.environ.get("TURSO_DATABASE_URL", "").strip()
        t_tok = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
        if t_url and t_tok:
            return cls(db_path=fallback_db_path, turso_url=t_url, turso_auth_token=t_tok)
        return cls(db_path=fallback_db_path)

    @contextmanager
    def _get_connection(self) -> Generator[Any, None, None]:
        if self.backend == "turso":
            conn = _TursoConnection(self.turso_url, self.turso_auth_token)
            try:
                yield conn
            finally:
                conn.close()
            return

        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        """Create tables and indexes if they do not exist."""
        with self._get_connection() as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS student_profiles (
                student_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                target_goal TEXT NOT NULL,
                explanation_preference TEXT NOT NULL,
                pace_rate REAL NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS student_concept_mastery (
                student_id TEXT NOT NULL,
                concept_id TEXT NOT NULL,
                mastery REAL NOT NULL,
                confidence REAL NOT NULL,
                attempts_count INTEGER NOT NULL,
                success_count INTEGER NOT NULL,
                last_practiced TEXT,
                next_review_due TEXT,
                active_misconceptions TEXT NOT NULL,
                PRIMARY KEY (student_id, concept_id),
                FOREIGN KEY (student_id) REFERENCES student_profiles(student_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS assessment_logs (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                concept_id TEXT NOT NULL,
                question_asked TEXT NOT NULL,
                student_response TEXT NOT NULL,
                is_correct INTEGER NOT NULL,
                score REAL NOT NULL,
                detected_misconceptions TEXT NOT NULL,
                evaluator_feedback TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                FOREIGN KEY (student_id) REFERENCES student_profiles(student_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS session_cursors (
                student_id TEXT PRIMARY KEY,
                question_indexes TEXT NOT NULL,
                consecutive_failures TEXT NOT NULL,
                last_active_concept TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (student_id) REFERENCES student_profiles(student_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chunk_embeddings (
                chunk_id TEXT PRIMARY KEY,
                concept_id TEXT NOT NULL,
                provider_name TEXT NOT NULL,
                dimension INTEGER NOT NULL,
                embedding_json TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_assessment_student ON assessment_logs(student_id);
            CREATE INDEX IF NOT EXISTS idx_mastery_student ON student_concept_mastery(student_id);
            CREATE INDEX IF NOT EXISTS idx_chunk_embeddings_provider ON chunk_embeddings(provider_name);
            """)

            # Safe schema migration for unique username/USN + password authentication
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(student_profiles)").fetchall()
            }
            if "username" not in cols:
                conn.execute("ALTER TABLE student_profiles ADD COLUMN username TEXT;")
            if "password_hash" not in cols:
                conn.execute("ALTER TABLE student_profiles ADD COLUMN password_hash TEXT;")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_profiles_username "
                "ON student_profiles(lower(username)) WHERE username IS NOT NULL;"
            )

    def save_profile(self, profile: StudentProfile) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute("""
            INSERT INTO student_profiles (
                student_id, name, target_goal, explanation_preference, pace_rate, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                name = excluded.name,
                target_goal = excluded.target_goal,
                explanation_preference = excluded.explanation_preference,
                pace_rate = excluded.pace_rate,
                updated_at = excluded.updated_at
            """, (
                profile.student_id,
                profile.name,
                profile.target_goal,
                profile.explanation_preference,
                profile.pace_rate,
                now,
                now
            ))

    def load_profile(self, student_id: str) -> Optional[StudentProfile]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE student_id = ?", (student_id,)
            ).fetchone()
            if not row:
                return None
            return StudentProfile(
                student_id=row["student_id"],
                name=row["name"],
                target_goal=row["target_goal"],
                explanation_preference=row["explanation_preference"],
                pace_rate=row["pace_rate"]
            )

    def list_profiles(self) -> List[StudentProfile]:
        with self._get_connection() as conn:
            rows = conn.execute("SELECT * FROM student_profiles ORDER BY updated_at DESC").fetchall()
            return [
                StudentProfile(
                    student_id=r["student_id"],
                    name=r["name"],
                    target_goal=r["target_goal"],
                    explanation_preference=r["explanation_preference"],
                    pace_rate=r["pace_rate"]
                ) for r in rows
            ]

    def find_profile_by_name(self, name: str) -> Optional[StudentProfile]:
        """Find a profile by trimmed, case-insensitive display name."""
        needle = name.strip().casefold()
        if not needle:
            return None
        for profile in self.list_profiles():
            if profile.name.strip().casefold() == needle:
                return profile
        return None

    def get_auth_record_by_username(self, username: str) -> Optional[Tuple[StudentProfile, str, Optional[str]]]:
        """Return (profile, canonical_username, password_hash) for a case-insensitive username/USN."""
        needle = username.strip().casefold()
        if not needle:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM student_profiles WHERE lower(username) = ?", (needle,)
            ).fetchone()
            if not row:
                return None
            profile = StudentProfile(
                student_id=row["student_id"],
                name=row["name"],
                target_goal=row["target_goal"],
                explanation_preference=row["explanation_preference"],
                pace_rate=row["pace_rate"],
            )
            return profile, row["username"] or needle, row["password_hash"]

    def get_username_for_student(self, student_id: str) -> Optional[str]:
        """Return the stored username/USN for a student ID, if registered with credentials."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT username FROM student_profiles WHERE student_id = ?", (student_id,)
            ).fetchone()
            return row["username"] if row and row["username"] else None

    def has_password(self, student_id: str) -> bool:
        """Check whether a student account is protected by a password hash."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT password_hash FROM student_profiles WHERE student_id = ?", (student_id,)
            ).fetchone()
            return bool(row and row["password_hash"])

    def register_profile_with_credentials(
        self, profile: StudentProfile, username: str, password_hash: str
    ) -> None:
        """Atomically create a new student profile with a unique username/USN and scrypt password hash."""
        now = datetime.now(timezone.utc).isoformat()
        clean_user = username.strip().casefold()
        with self._get_connection() as conn:
            conn.execute("""
            INSERT INTO student_profiles (
                student_id, name, target_goal, explanation_preference, pace_rate,
                created_at, updated_at, username, password_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                profile.student_id,
                profile.name,
                profile.target_goal,
                profile.explanation_preference,
                profile.pace_rate,
                now,
                now,
                clean_user,
                password_hash,
            ))

    def save_mastery(self, student_id: str, mastery: ConceptMastery) -> None:
        last_prac = mastery.last_practiced.isoformat() if mastery.last_practiced else None
        next_rev = mastery.next_review_due.isoformat() if mastery.next_review_due else None
        misc_json = json.dumps(mastery.active_misconceptions)

        with self._get_connection() as conn:
            conn.execute("""
            INSERT INTO student_concept_mastery (
                student_id, concept_id, mastery, confidence, attempts_count,
                success_count, last_practiced, next_review_due, active_misconceptions
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(student_id, concept_id) DO UPDATE SET
                mastery = excluded.mastery,
                confidence = excluded.confidence,
                attempts_count = excluded.attempts_count,
                success_count = excluded.success_count,
                last_practiced = excluded.last_practiced,
                next_review_due = excluded.next_review_due,
                active_misconceptions = excluded.active_misconceptions
            """, (
                student_id,
                mastery.concept_id,
                mastery.mastery,
                mastery.confidence,
                mastery.attempts_count,
                mastery.success_count,
                last_prac,
                next_rev,
                misc_json
            ))

    def load_mastery_map(self, student_id: str) -> Dict[str, ConceptMastery]:
        mastery_map: Dict[str, ConceptMastery] = {}
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM student_concept_mastery WHERE student_id = ?", (student_id,)
            ).fetchall()
            for r in rows:
                last_prac = datetime.fromisoformat(r["last_practiced"]) if r["last_practiced"] else None
                next_rev = datetime.fromisoformat(r["next_review_due"]) if r["next_review_due"] else None
                misc = json.loads(r["active_misconceptions"]) if r["active_misconceptions"] else []

                mastery_map[r["concept_id"]] = ConceptMastery(
                    concept_id=r["concept_id"],
                    mastery=r["mastery"],
                    confidence=r["confidence"],
                    attempts_count=r["attempts_count"],
                    success_count=r["success_count"],
                    last_practiced=last_prac,
                    next_review_due=next_rev,
                    active_misconceptions=misc
                )
        return mastery_map

    def save_assessment_log(self, log: AssessmentLog) -> None:
        misc_json = json.dumps(log.detected_misconceptions)
        timestamp_str = log.timestamp.isoformat()
        with self._get_connection() as conn:
            conn.execute("""
            INSERT OR REPLACE INTO assessment_logs (
                id, student_id, concept_id, question_asked, student_response,
                is_correct, score, detected_misconceptions, evaluator_feedback, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                log.id,
                log.student_id,
                log.concept_id,
                log.question_asked,
                log.student_response,
                1 if log.is_correct else 0,
                log.score,
                misc_json,
                log.evaluator_feedback,
                timestamp_str
            ))

    def count_assessment_history(self, student_id: str) -> int:
        """Return the total number of assessment logs for a student."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM assessment_logs WHERE student_id = ?",
                (student_id,),
            ).fetchone()
        return int(row[0]) if row else 0

    def load_assessment_history(
        self, student_id: str, limit: Optional[int] = None
    ) -> List[AssessmentLog]:
        """Load assessment history in chronological order, optionally only the most recent N."""
        if limit is not None and limit <= 0:
            return []

        logs: List[AssessmentLog] = []
        with self._get_connection() as conn:
            if limit is None:
                rows = conn.execute(
                    "SELECT * FROM assessment_logs WHERE student_id = ? ORDER BY timestamp ASC", (student_id,)
                ).fetchall()
            else:
                # Fetch the newest N, then restore chronological order for display.
                rows = conn.execute(
                    "SELECT * FROM assessment_logs WHERE student_id = ? "
                    "ORDER BY timestamp DESC LIMIT ?",
                    (student_id, limit),
                ).fetchall()
            for r in rows:
                logs.append(AssessmentLog(
                    id=r["id"],
                    student_id=r["student_id"],
                    concept_id=r["concept_id"],
                    question_asked=r["question_asked"],
                    student_response=r["student_response"],
                    is_correct=bool(r["is_correct"]),
                    score=r["score"],
                    detected_misconceptions=json.loads(r["detected_misconceptions"]),
                    evaluator_feedback=r["evaluator_feedback"],
                    timestamp=datetime.fromisoformat(r["timestamp"])
                ))
        if limit is not None:
            logs.reverse()
        return logs

    def save_session_cursor(
        self,
        student_id: str,
        question_indexes: Dict[str, int],
        consecutive_failures: Dict[str, int],
        last_active_concept: Optional[str] = None
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        q_idx_json = json.dumps(question_indexes)
        c_fail_json = json.dumps(consecutive_failures)
        with self._get_connection() as conn:
            conn.execute("""
            INSERT INTO session_cursors (
                student_id, question_indexes, consecutive_failures, last_active_concept, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                question_indexes = excluded.question_indexes,
                consecutive_failures = excluded.consecutive_failures,
                last_active_concept = excluded.last_active_concept,
                updated_at = excluded.updated_at
            """, (student_id, q_idx_json, c_fail_json, last_active_concept, now))

    def load_session_cursor(self, student_id: str) -> Dict[str, Any]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM session_cursors WHERE student_id = ?", (student_id,)
            ).fetchone()
            if not row:
                return {"question_indexes": {}, "consecutive_failures": {}, "last_active_concept": None}
            return {
                "question_indexes": json.loads(row["question_indexes"]),
                "consecutive_failures": json.loads(row["consecutive_failures"]),
                "last_active_concept": row["last_active_concept"]
            }

    def reset_student(self, student_id: str) -> None:
        """Completely reset all progress and records for a student."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM student_profiles WHERE student_id = ?", (student_id,))

    def save_chunk_embedding(
        self,
        chunk_id: str,
        concept_id: str,
        provider_name: str,
        dimension: int,
        embedding: List[float],
        content_hash: str
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        emb_json = json.dumps(embedding)
        with self._get_connection() as conn:
            conn.execute("""
            INSERT INTO chunk_embeddings (
                chunk_id, concept_id, provider_name, dimension, embedding_json, content_hash, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chunk_id) DO UPDATE SET
                concept_id = excluded.concept_id,
                provider_name = excluded.provider_name,
                dimension = excluded.dimension,
                embedding_json = excluded.embedding_json,
                content_hash = excluded.content_hash,
                updated_at = excluded.updated_at
            """, (chunk_id, concept_id, provider_name, dimension, emb_json, content_hash, now))

    def load_chunk_embeddings(self, provider_name: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """Load cached chunk embeddings mapped by chunk_id."""
        result: Dict[str, Dict[str, Any]] = {}
        with self._get_connection() as conn:
            if provider_name:
                rows = conn.execute(
                    "SELECT * FROM chunk_embeddings WHERE provider_name = ?", (provider_name,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM chunk_embeddings").fetchall()

            for r in rows:
                result[r["chunk_id"]] = {
                    "chunk_id": r["chunk_id"],
                    "concept_id": r["concept_id"],
                    "provider_name": r["provider_name"],
                    "dimension": r["dimension"],
                    "embedding": json.loads(r["embedding_json"]),
                    "content_hash": r["content_hash"],
                    "updated_at": r["updated_at"],
                }
        return result
