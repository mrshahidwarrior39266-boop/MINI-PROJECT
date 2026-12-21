"""
Integration & security tests for unique Username/USN + Password authentication:
- Same Full Name collision prevention (two learners named "Shahid Ahmed" stay strictly isolated)
- Salted scrypt password hashing & constant-time verification
- Signed stateless session cookies (verifiable even when in-memory session_profiles is empty)
- Legacy /api/students/identify cannot hijack password-protected accounts
- Password hash is never exposed in API responses
- Certificate uses the authenticated learner's exact Full Name
"""
import json
import threading
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

import pytest

from app.models.student import ConceptMastery
from app.server import STATE, ThreadedHTTPServer, TutorHTTPRequestHandler, sign_session_token, verify_session_token
from app.services.student_repository import StudentRepository, hash_password, verify_password


@pytest.fixture()
def auth_server_url(tmp_path):
    orig_repo = STATE.repository
    orig_sessions = dict(STATE.session_profiles)
    orig_coords = dict(STATE._coordinators_by_student)
    orig_active = STATE.active_profile

    STATE.repository = StudentRepository(tmp_path / "test_auth.db")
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


def test_scrypt_hash_and_signed_token_helpers():
    h1 = hash_password("secret123")
    h2 = hash_password("secret123")
    assert h1 != h2  # unique random salt per hash
    assert verify_password("secret123", h1) is True
    assert verify_password("wrong", h1) is False
    assert verify_password("secret123", "bad$format") is False

    tok = sign_session_token("stu_2av23cs001")
    assert verify_session_token(tok) == "stu_2av23cs001"
    assert verify_session_token(tok[:-1] + ("0" if tok[-1] != "0" else "1")) is None


def test_two_users_same_full_name_stay_isolated(auth_server_url):
    req_a, jar_a = _make_client()
    req_b, jar_b = _make_client()

    # Register Shahid #1 and Shahid #2 with exact same Full Name, different VTU USNs
    st_a, res_a, _ = req_a(
        f"{auth_server_url}/api/auth/register",
        method="POST",
        payload={"full_name": "Shahid Ahmed", "username": "2AV23CS001", "password": "passwordA1"},
    )
    assert st_a == 200
    assert res_a["active_student"]["name"] == "Shahid Ahmed"
    assert res_a["active_student"]["username"] == "2AV23CS001"
    assert "password_hash" not in json.dumps(res_a)
    sid_a = res_a["active_student"]["student_id"]

    st_b, res_b, _ = req_b(
        f"{auth_server_url}/api/auth/register",
        method="POST",
        payload={"full_name": "Shahid Ahmed", "username": "2AV23CS002", "password": "passwordB2"},
    )
    assert st_b == 200
    assert res_b["active_student"]["name"] == "Shahid Ahmed"
    assert res_b["active_student"]["username"] == "2AV23CS002"
    sid_b = res_b["active_student"]["student_id"]
    assert sid_a != sid_b

    # Duplicate USN (case-insensitive) fails with 409 and exact message
    with pytest.raises(urllib.error.HTTPError) as dup_exc:
        req_b(
            f"{auth_server_url}/api/auth/register",
            method="POST",
            payload={"full_name": "Other Shahid", "username": "2av23cs001", "password": "passwordC3"},
        )
    assert dup_exc.value.code == 409
    dup_body = json.loads(dup_exc.value.read().decode("utf-8"))
    assert dup_body["message"] == "Username/USN already exists"

    # Give Shahid #1 85% on py.variables; Shahid #2 must stay at 0%
    STATE.repository.save_mastery(
        sid_a,
        ConceptMastery(concept_id="py.variables", mastery=0.85, confidence=0.74, attempts_count=3, success_count=3),
    )

    # Simulate serverless multi-instance restart by clearing in-memory session_profiles
    STATE.session_profiles.clear()
    _, status_a, _ = req_a(f"{auth_server_url}/api/status")
    _, status_b, _ = req_b(f"{auth_server_url}/api/status")
    assert status_a["active_student"]["student_id"] == sid_a
    assert status_b["active_student"]["student_id"] == sid_b
    assert "py.variables" in status_a["frontier"]["mastered"]
    assert status_b["frontier"]["mastered"] == []

    # Legacy identify endpoint cannot hijack a password-protected account by Full Name
    req_c, _ = _make_client()
    with pytest.raises(urllib.error.HTTPError) as hijack_exc:
        req_c(
            f"{auth_server_url}/api/students/identify",
            method="POST",
            payload={"name": "Shahid Ahmed"},
        )
    assert hijack_exc.value.code == 401


def test_vtu_usn_format_enforced_on_register_and_login(auth_server_url):
    req, _ = _make_client()
    invalid_usns = [
        "shahid_01",
        "5AV23CS001",   # region must be 1-4
        "0AV23CS001",   # region must be 1-4
        "2AV23CS01",    # 9 chars
        "2AV23CS0012",  # 11 chars
        "2A123CS001",   # digit in college code
        "2AV23C1001",   # digit in branch code
        "1234567890",
    ]
    for bad in invalid_usns:
        with pytest.raises(urllib.error.HTTPError) as reg_exc:
            req(
                f"{auth_server_url}/api/auth/register",
                method="POST",
                payload={"full_name": "Test Student", "username": bad, "password": "password123"},
            )
        assert reg_exc.value.code == 400, f"Expected 400 for register USN {bad}"

        with pytest.raises(urllib.error.HTTPError) as log_exc:
            req(
                f"{auth_server_url}/api/auth/login",
                method="POST",
                payload={"username": bad, "password": "password123"},
            )
        assert log_exc.value.code == 400, f"Expected 400 for login USN {bad}"


def test_login_validation_logout_and_certificate_name(auth_server_url):
    req, jar = _make_client()

    # Short password rejected
    with pytest.raises(urllib.error.HTTPError) as pw_exc:
        req(
            f"{auth_server_url}/api/auth/register",
            method="POST",
            payload={"full_name": "Priya Nair", "username": "1RV23IS045", "password": "123"},
        )
    assert pw_exc.value.code == 400

    # Valid registration (lowercase input normalizes to uppercase VTU USN)
    _, reg, _ = req(
        f"{auth_server_url}/api/auth/register",
        method="POST",
        payload={"full_name": "Priya Nair", "username": "1rv23is045", "password": "strongPassword!"},
    )
    assert reg["active_student"]["username"] == "1RV23IS045"
    sid = reg["active_student"]["student_id"]

    # Logout clears session cookie
    _, lo, headers = req(f"{auth_server_url}/api/auth/logout", method="POST", payload={})
    assert lo["success"] is True
    assert "Max-Age=0" in headers.get("Set-Cookie", "")

    # Wrong password rejected with 401
    with pytest.raises(urllib.error.HTTPError) as bad_exc:
        req(
            f"{auth_server_url}/api/auth/login",
            method="POST",
            payload={"username": "1rv23is045", "password": "wrongPassword!"},
        )
    assert bad_exc.value.code == 401

    # Valid login restores exact account
    _, login_res, _ = req(
        f"{auth_server_url}/api/auth/login",
        method="POST",
        payload={"username": "1RV23IS045", "password": "strongPassword!"},
    )
    assert login_res["active_student"]["student_id"] == sid
    assert login_res["active_student"]["name"] == "Priya Nair"
    assert login_res["active_student"]["username"] == "1RV23IS045"

    # Complete all 8 chapters -> certificate uses Full Name ("Priya Nair")
    for cid in STATE.graph_service.concepts:
        STATE.repository.save_mastery(
            sid,
            ConceptMastery(concept_id=cid, mastery=0.90, confidence=0.88, attempts_count=3, success_count=3),
        )
    st_cert, cert, _ = req(f"{auth_server_url}/api/certificate")
    assert st_cert == 200
    assert cert["recipient_name"] == "Priya Nair"
    assert cert["certificate_title"] == "Certificate of Completion"
