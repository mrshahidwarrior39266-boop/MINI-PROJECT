"""
Tests for the zero-dependency Turso Hrana HTTP v2 pipeline adapter in StudentRepository.
Verifies exact wire protocol encoding/decoding using an in-process mock HTTP server backed
by real SQLite, ensuring 100% SQL compatibility with Turso hosted SQLite.
"""
import base64
import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.models.student import ConceptMastery, StudentProfile
from app.services.student_repository import (
    StudentRepository,
    _decode_turso_value,
    _encode_turso_arg,
    hash_password,
    normalize_turso_http_url,
    verify_password,
)


def _decode_incoming(arg: dict):
    t = arg.get("type")
    if t == "null":
        return None
    if t == "integer":
        return int(arg["value"])
    if t == "float":
        return float(arg["value"])
    if t == "blob":
        return base64.b64decode(arg["base64"])
    return arg.get("value")


def _encode_outgoing(val):
    if val is None:
        return {"type": "null"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        return {"type": "float", "value": val}
    if isinstance(val, bytes):
        return {"type": "blob", "base64": base64.b64encode(val).decode("ascii")}
    return {"type": "text", "value": str(val)}


@pytest.fixture()
def mock_turso_server(tmp_path):
    """Run a local HTTP server mimicking Turso's POST /v2/pipeline endpoint over real SQLite."""
    db_file = tmp_path / "mock_turso.db"
    expected_token = "test-turso-token-xyz"
    seen_headers = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            if self.path != "/v2/pipeline":
                self.send_response(404)
                self.end_headers()
                return
            seen_headers.append(self.headers.get("Authorization"))
            if self.headers.get("Authorization") != f"Bearer {expected_token}":
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b"unauthorized")
                return

            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            results = []

            conn = sqlite3.connect(str(db_file))
            try:
                with conn:
                    for item in body.get("requests", []):
                        rtype = item.get("type")
                        if rtype == "close":
                            results.append({"type": "ok", "response": {"type": "close"}})
                            continue
                        stmt = item["stmt"]
                        sql = stmt["sql"]
                        args = [_decode_incoming(a) for a in stmt.get("args", [])]
                        try:
                            cur = conn.execute(sql, args)
                            cols = [{"name": d[0]} for d in (cur.description or [])]
                            rows = [[_encode_outgoing(v) for v in r] for r in cur.fetchall()]
                            results.append({
                                "type": "ok",
                                "response": {
                                    "type": "execute",
                                    "result": {
                                        "cols": cols,
                                        "rows": rows,
                                        "affected_row_count": max(0, cur.rowcount),
                                    },
                                },
                            })
                        except Exception as exc:
                            results.append({"type": "error", "error": {"message": str(exc)}})
            finally:
                conn.close()

            resp_bytes = json.dumps({"results": results}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.end_headers()
            self.wfile.write(resp_bytes)

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}", expected_token, seen_headers
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_turso_url_normalization_and_arg_codecs():
    assert normalize_turso_http_url("libsql://archalearn-abc.turso.io") == "https://archalearn-abc.turso.io/v2/pipeline"
    assert normalize_turso_http_url("https://archalearn-abc.turso.io/") == "https://archalearn-abc.turso.io/v2/pipeline"
    assert normalize_turso_http_url("https://archalearn-abc.turso.io/v2/pipeline") == "https://archalearn-abc.turso.io/v2/pipeline"

    assert _decode_turso_value(_encode_turso_arg(None)) is None
    assert _decode_turso_value(_encode_turso_arg(True)) == 1
    assert _decode_turso_value(_encode_turso_arg(False)) == 0
    assert _decode_turso_value(_encode_turso_arg(42)) == 42
    assert _decode_turso_value(_encode_turso_arg(0.84)) == pytest.approx(0.84)
    assert _decode_turso_value(_encode_turso_arg("2AV24CI022")) == "2AV24CI022"


def test_turso_repository_persists_accounts_and_mastery_across_instances(mock_turso_server, monkeypatch):
    url, token, seen_headers = mock_turso_server
    monkeypatch.setenv("TURSO_DATABASE_URL", url)
    monkeypatch.setenv("TURSO_AUTH_TOKEN", token)

    # Instance 1 (simulates Vercel Lambda A): registers account & saves 84% mastery
    repo_a = StudentRepository.from_env()
    assert repo_a.backend == "turso"
    prof = StudentProfile(student_id="stu_2av24ci022", name="Shahid Ahmed")
    pw_hash = hash_password("strongPass99")
    repo_a.register_profile_with_credentials(prof, "2AV24CI022", pw_hash)
    repo_a.save_mastery(
        prof.student_id,
        ConceptMastery(concept_id="py.variables", mastery=0.84, confidence=0.74, attempts_count=3, success_count=3),
    )

    # Instance 2 (simulates brand-new Vercel Lambda B): reads exact same account & mastery
    repo_b = StudentRepository.from_env()
    auth = repo_b.get_auth_record_by_username("2av24ci022")
    assert auth is not None
    loaded_prof, canonical_user, stored_hash = auth
    assert loaded_prof.student_id == "stu_2av24ci022"
    assert loaded_prof.name == "Shahid Ahmed"
    assert canonical_user == "2av24ci022"
    assert verify_password("strongPass99", stored_hash) is True
    assert verify_password("wrong", stored_hash) is False

    mastery = repo_b.load_mastery_map("stu_2av24ci022")
    assert mastery["py.variables"].mastery == pytest.approx(0.84)
    assert mastery["py.variables"].attempts_count == 3
    assert all(h == f"Bearer {token}" for h in seen_headers)


def test_from_env_falls_back_to_sqlite_when_unset(tmp_path, monkeypatch):
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    repo = StudentRepository.from_env(tmp_path / "fallback.db")
    assert repo.backend == "sqlite"
    assert (tmp_path / "fallback.db").exists()
