"""
Regression & integration tests for:
1. Chapter unlocking at >= 70% (including 80% mastery scenarios) across DAG prerequisites
2. Cookie issuance on POST /api/students/identify (Vercel static /app/ fix)
3. Immediate frontier & mastery_map payloads on POST /api/evaluate and POST /api/evaluate-followup
4. Cold-start serverless snapshot recovery via POST /api/students/identify & /api/students/sync
5. Official Certificate JSON & printable HTML generation with exact entered learner name & XSS escaping
"""
import json
import threading
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

import pytest

from app.models.student import ConceptMastery
from app.server import STATE, ThreadedHTTPServer, TutorHTTPRequestHandler


@pytest.fixture()
def live_server_url(tmp_path):
    """Run an isolated HTTP server instance backed by a temporary SQLite DB."""
    from app.services.student_repository import StudentRepository

    orig_repo = STATE.repository
    orig_sessions = dict(STATE.session_profiles)
    orig_coords = dict(STATE._coordinators_by_student)
    orig_active = STATE.active_profile

    STATE.repository = StudentRepository(tmp_path / "test_unlock_cert.db")
    STATE.session_profiles = {}
    STATE._coordinators_by_student = {}
    STATE._rebuild_coordinator()

    server = ThreadedHTTPServer(("127.0.0.1", 0), TutorHTTPRequestHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        STATE.repository = orig_repo
        STATE.session_profiles = orig_sessions
        STATE._coordinators_by_student = orig_coords
        STATE.active_profile = orig_active
        STATE._rebuild_coordinator()


def _make_client():
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def req(url, method="GET", payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        r = urllib.request.Request(url, data=data, headers=headers, method=method)
        with opener.open(r, timeout=10) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw) if "application/json" in ctype else raw
            return resp.status, parsed, dict(resp.headers)

    return req, jar


def test_identify_sets_cookie_and_unlocks_next_chapter_at_80_pct(live_server_url):
    req, jar = _make_client()

    # 1. Identify sets archalearn_sid cookie even when /app/ was served statically
    status, id_data, _ = req(
        f"{live_server_url}/api/students/identify",
        method="POST",
        payload={"name": "Aisha Khan"},
    )
    assert status == 200
    assert id_data["created"] is True
    assert any(c.name == "archalearn_sid" and c.value for c in jar)
    sid = id_data["active_student"]["student_id"]

    # 2. Directly verify 80% mastery in DB unlocks Chapter 2 (py.data_types) immediately
    #    even if coordinator in-memory state was stale!
    STATE.repository.save_mastery(
        sid,
        ConceptMastery(
            concept_id="py.variables",
            mastery=0.80,
            confidence=0.74,
            attempts_count=3,
            success_count=3,
        ),
    )
    # Intentionally confirm /api/curriculum and /api/status sync from SQLite
    _, status_data, _ = req(f"{live_server_url}/api/status")
    assert status_data["mastery_threshold"] == 0.70
    assert "py.variables" in status_data["frontier"]["mastered"]
    assert "py.data_types" in status_data["frontier"]["ready"]
    assert "py.data_types" not in status_data["frontier"]["locked"]
    # Chapter 3 (operators) still requires py.data_types too
    assert "py.operators_expressions" in status_data["frontier"]["locked"]

    _, curr_data, _ = req(f"{live_server_url}/api/curriculum")
    assert curr_data["mastery_threshold"] == 0.70
    assert "py.data_types" in curr_data["frontier"]["ready"]
    ch2 = next(c for c in curr_data["concepts"] if c["id"] == "py.data_types")
    assert ch2["is_locked"] is False
    assert ch2["status"] == "ready"


def test_evaluate_returns_immediate_frontier_and_mastery_map(live_server_url):
    req, _ = _make_client()
    req(f"{live_server_url}/api/students/identify", method="POST", payload={"name": "Rohan Patel"})

    _, q_data, _ = req(f"{live_server_url}/api/questions/py.variables")
    questions = q_data["questions"]
    assert len(questions) >= 3

    # Submit the verified canonical answer for Q1, Q2, Q3 of Chapter 1 (py.variables)
    last_res = None
    for q in questions[:3]:
        status, last_res, _ = req(
            f"{live_server_url}/api/evaluate",
            method="POST",
            payload={
                "concept_id": "py.variables",
                "question_id": q["id"],
                "question_prompt": q["prompt"],
                "student_answer": q["canonical_answer"],
            },
        )
        assert status == 200
        assert "frontier" in last_res
        assert "mastery_map" in last_res
        assert "py.variables" in last_res["mastery_map"]

    assert last_res["updated_mastery"] >= 0.70
    assert "py.variables" in last_res["frontier"]["mastered"]
    assert "py.data_types" in last_res["frontier"]["ready"]
    assert "py.data_types" not in last_res["frontier"]["locked"]


def test_vercel_cold_start_snapshot_recovery(live_server_url, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    req, _ = _make_client()

    snapshot = {
        "mastery_map": {
            "py.variables": {
                "mastery": 0.84,
                "confidence": 0.74,
                "attempts_count": 3,
                "success_count": 3,
                "active_misconceptions": [],
            }
        },
        "cursor": {
            "last_active_concept": "py.data_types",
            "question_indexes": {"py.data_types": 0},
            "consecutive_failures": {},
        },
    }

    status, id_data, _ = req(
        f"{live_server_url}/api/students/identify",
        method="POST",
        payload={"name": "Meera Nair", "client_snapshot": snapshot},
    )
    assert status == 200
    assert id_data["created"] is False

    _, curr, _ = req(f"{live_server_url}/api/curriculum")
    assert "py.variables" in curr["frontier"]["mastered"]
    assert "py.data_types" in curr["frontier"]["ready"]
    assert "py.data_types" not in curr["frontier"]["locked"]

    # Sync with stale/lower snapshot must NEVER overwrite higher server mastery
    stale_snapshot = {
        "mastery_map": {
            "py.variables": {
                "mastery": 0.20,
                "confidence": 0.30,
                "attempts_count": 1,
                "success_count": 0,
            }
        }
    }
    _, sync_res, _ = req(
        f"{live_server_url}/api/students/sync",
        method="POST",
        payload={"client_snapshot": stale_snapshot},
    )
    assert sync_res["restored"] == 0
    assert sync_res["mastery_map"]["py.variables"] == pytest.approx(0.84, abs=1e-4)


def test_official_certificate_json_and_html_with_name_and_escaping(live_server_url):
    import urllib.error

    req, _ = _make_client()
    learner_name = "Dr. Ada <Lovelace> & Co."
    req(f"{live_server_url}/api/students/identify", method="POST", payload={"name": learner_name})

    # Grant 80% on 1 chapter only -> certificate MUST stay locked (HTTP 403)
    _, st, _ = req(f"{live_server_url}/api/status")
    sid = st["active_student"]["student_id"]
    STATE.repository.save_mastery(
        sid,
        ConceptMastery(
            concept_id="py.variables",
            mastery=0.82,
            confidence=0.74,
            attempts_count=3,
            success_count=3,
        ),
    )

    with pytest.raises(urllib.error.HTTPError) as exc_json:
        req(f"{live_server_url}/api/certificate")
    assert exc_json.value.code == 403
    locked_payload = json.loads(exc_json.value.read().decode("utf-8"))
    assert locked_payload["eligible"] is False
    assert locked_payload["mastered_count"] == 1
    assert locked_payload["total_concepts"] == 8
    assert locked_payload["remaining_count"] == 7

    with pytest.raises(urllib.error.HTTPError) as exc_html:
        req(f"{live_server_url}/api/certificate?format=html")
    assert exc_html.value.code == 403
    locked_html = exc_html.value.read().decode("utf-8")
    assert "Certificate Locked" in locked_html
    assert "Dr. Ada &lt;Lovelace&gt; &amp; Co." in locked_html
    assert "ARCH-CERT-" not in locked_html

    # Complete all remaining 7 chapters -> certificate unlocks (HTTP 200)
    for cid in [
        "py.data_types",
        "py.operators_expressions",
        "py.conditionals",
        "py.lists_sequences",
        "py.for_loops",
        "py.while_loops",
        "py.functions",
    ]:
        STATE.repository.save_mastery(
            sid,
            ConceptMastery(
                concept_id=cid,
                mastery=0.88,
                confidence=0.85,
                attempts_count=3,
                success_count=3,
            ),
        )
    status, full_cert, _ = req(f"{live_server_url}/api/certificate")
    assert status == 200
    assert full_cert["recipient_name"] == learner_name
    assert full_cert["certificate_id"].startswith("ARCH-CERT-")
    assert full_cert["is_full_completion"] is True
    assert full_cert["eligible"] is True
    assert full_cert["certificate_title"] == "Certificate of Completion"
    assert full_cert["mastered_count"] == 8

    # Printable HTML properly escapes name, has official structure, and omits individual lesson names
    status_h, html_doc, headers = req(f"{live_server_url}/api/certificate?format=html")
    assert status_h == 200
    assert "text/html" in headers.get("Content-Type", "")
    assert "Dr. Ada &lt;Lovelace&gt; &amp; Co." in html_doc
    assert "<Lovelace>" not in html_doc
    assert "@page" in html_doc
    assert full_cert["certificate_id"] in html_doc
    assert "SHA-256" in html_doc
    for lesson_title in [
        "Variables and Assignment",
        "Primitive Data Types",
        "Operators and Expressions",
        "Conditional Branching",
        "Lists and Sequences",
        "For Loops and Iteration",
        "While Loops and Loop Control",
        "Functions, Parameters, and Return Values",
    ]:
        assert lesson_title not in html_doc
