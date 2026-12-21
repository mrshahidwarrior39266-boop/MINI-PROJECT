"""
End-to-end verification tests for SOTA educational & retrieval accuracy upgrades:
1. Hybrid Search RAG (Dense Cosine + Okapi BM25 + Reciprocal Rank Fusion RRF)
2. Hybrid BKT + Evidence EMA latent mastery updates
3. FSRS-inspired DSR Spaced Repetition (Difficulty, Stability, Retrievability)
4. Socratic Guardrails (Correct-Answer-Trap check & Socratic follow-up prompting)
5. AST Sandboxed Python Execution Tracer & Security Isolation
6. Live Server Cookie-Session Isolation & Execution Tracer Endpoints
"""
import json
import threading
import time
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

import pytest

from app.models.student import ConceptMastery, StudentProfile
from app.models.evaluator import LLMEvaluationRequest
from app.services.semantic_rag import SemanticRAGService
from app.services.student_state import StudentStateService
from app.services.spaced_repetition import SpacedRepetitionEngine
from app.services.llm_evaluator import LLMEvaluator
from app.services.question_service import QuestionService
from app.services.execution_tracer import trace_python_execution, evaluate_python_snippet
from app.server import TutorHTTPRequestHandler, ThreadedHTTPServer, STATE


ROOT_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_FILE = ROOT_DIR / "app" / "data" / "python_knowledge.json"
QUESTIONS_FILE = ROOT_DIR / "app" / "data" / "curriculum_questions.json"


# ---------------------------------------------------------------------------
# 1. Hybrid RAG (BM25 + Dense + RRF)
# ---------------------------------------------------------------------------
def test_hybrid_rag_bm25_rrf_boosts_exact_python_tokens():
    rag = SemanticRAGService(knowledge_file=KNOWLEDGE_FILE)
    res = rag.retrieve(query="// floor division operator 7 // 2", top_k=3)

    assert len(res.matches) >= 1
    top = res.matches[0]
    assert top.chunk.concept_id == "py.operators_expressions"
    assert top.retrieval_method == "hybrid"
    assert top.bm25_score > 0.0
    assert top.rrf_score > 0.0
    assert 0.0 <= top.similarity_score <= 1.0


# ---------------------------------------------------------------------------
# 2. Hybrid BKT + Evidence EMA & FSRS DSR Spaced Repetition
# ---------------------------------------------------------------------------
def test_bkt_mastery_progression_and_misconception_guard():
    profile = StudentProfile(student_id="test_bkt_01", name="BKT Tester")
    state = StudentStateService(profile)

    r1, _ = state.record_assessment("py.variables", "Q1", "A1", 1.0)
    m1 = r1.mastery
    r2, _ = state.record_assessment("py.variables", "Q2", "A2", 1.0)
    m2 = r2.mastery
    r3, _ = state.record_assessment("py.variables", "Q3", "A3", 1.0)
    m3 = r3.mastery
    assert 0.35 < m1 < 0.70
    assert m2 < 0.70
    assert m3 >= 0.70

    # Slip / misconception keeps learner below mastery threshold
    state_err = StudentStateService(StudentProfile(student_id="test_bkt_02", name="Err Tester"))
    r_err, _ = state_err.record_assessment(
        "py.variables",
        "Why x = x + 1",
        "permanent math equation",
        score=0.35,
        detected_misconceptions=["variable_permanent_link"],
    )
    assert r_err.mastery < 0.25


def test_mastery_does_not_collapse_to_zero_after_earlier_successes_and_recovers():
    profile = StudentProfile(student_id="test_bkt_03", name="Beginner Q3 Tester")
    state = StudentStateService(profile)

    # Solve Q1 and Q2 first
    r1, _ = state.record_assessment("py.variables", "Q1", "A1", 1.0)
    r2, _ = state.record_assessment("py.variables", "Q2", "A2", 1.0)
    assert r2.mastery >= 0.65

    # Now fail Q3 5 times in a row with misconception penalties
    for idx in range(5):
        r_fail, _ = state.record_assessment(
            "py.variables",
            "Q3",
            "x = y; y = x",
            score=0.0,
            detected_misconceptions=["swap_data_loss"],
        )
        assert r_fail.mastery >= 0.38, f"Mastery collapsed to {r_fail.mastery} on miss #{idx + 1}"

    # Completing Q3 (or finishing scaffold steps) recovers mastery cleanly above 70%
    r_recover, _ = state.record_assessment("py.variables", "Q3", "temp = x; x = y; y = temp", 1.0)
    assert r_recover.mastery >= 0.70


def test_dsr_difficulty_dampens_stability_and_computes_interval():
    sr = SpacedRepetitionEngine()
    easy = ConceptMastery(concept_id="c1", mastery=0.9, attempts_count=3, success_count=3)
    hard = ConceptMastery(
        concept_id="c1",
        mastery=0.6,
        attempts_count=5,
        success_count=3,
        active_misconceptions=["swap_overwrite_loss"],
    )

    assert sr.calculate_difficulty(hard) > sr.calculate_difficulty(easy)
    assert sr.calculate_stability(easy) > sr.calculate_stability(hard)
    assert sr.optimal_review_interval(easy) > sr.optimal_review_interval(hard)


# ---------------------------------------------------------------------------
# 3. Socratic Correct-Answer-Trap & Anti-Disclosure Guardrails
# ---------------------------------------------------------------------------
def test_socratic_guardrails_catch_terse_explanation_and_guide_failures():
    q_service = QuestionService(QUESTIONS_FILE)
    evaluator = LLMEvaluator(question_service=q_service)

    req_terse = LLMEvaluationRequest(
        concept_id="py.conditionals",
        concept_title="Conditional Branching",
        question="Why does elif differ from multiple if statements?",
        student_response="only first branch runs",
    )
    res_terse = evaluator.evaluate(req_terse, force_fallback=True)
    assert res_terse.follow_up_challenge is not None

    req_wrong = LLMEvaluationRequest(
        concept_id="py.variables",
        concept_title="Variables",
        question="What does x = x + 1 do?",
        student_response="no idea",
    )
    res_wrong = evaluator.evaluate(req_wrong, force_fallback=True)
    assert not res_wrong.is_correct
    assert res_wrong.follow_up_challenge


# ---------------------------------------------------------------------------
# 4. Sandboxed AST Execution Tracer & Security Sandbox Boundaries
# ---------------------------------------------------------------------------
def test_execution_tracer_captures_line_by_line_frames_and_stdout():
    code = "a = 10\nb = a\na = a + 5\nprint(a, b)"
    trace = trace_python_execution(code, max_steps=40)

    assert trace["ok"] is True
    assert trace["error"] is None
    assert "15 10" in trace["stdout"]
    assert trace["total_steps"] >= 4
    final_map = {v["name"]: v["value"] for v in trace["final_variables"]}
    assert final_map["a"] == "15"
    assert final_map["b"] == "10"


def test_execution_tracer_blocks_unsafe_imports_and_infinite_loops():
    unsafe_import = trace_python_execution("import os\nos.listdir('.')")
    assert unsafe_import["ok"] is False
    assert "Disallowed Python syntax" in unsafe_import["error"]

    unsafe_call = trace_python_execution("open('secret.txt', 'w')")
    assert unsafe_call["ok"] is False
    assert "Disallowed identifier" in unsafe_call["error"]

    inf_loop = trace_python_execution("x = 0\nwhile True:\n    x += 1", max_steps=15)
    assert inf_loop["ok"] is False
    assert inf_loop["step_limit_reached"] is True

    snippet_ok = evaluate_python_snippet(
        "def add(x, y):\n    return x + y",
        check_code="assert add(2, 3) == 5",
    )
    assert snippet_ok["passed"] is True


# ---------------------------------------------------------------------------
# 5. Live Server Endpoints: Trace API & Per-Browser Session Cookie Isolation
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def server_url():
    original_profile = STATE.active_profile
    httpd = ThreadedHTTPServer(("127.0.0.1", 0), TutorHTTPRequestHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    httpd.shutdown()
    httpd.server_close()
    STATE._activate_profile(original_profile)


def test_live_trace_endpoint_and_cookie_session_isolation(server_url):
    # Test /api/memory/trace endpoint
    req = urllib.request.Request(
        f"{server_url}/api/memory/trace",
        data=json.dumps({"code": "nums = [1, 2]\nnums.append(3)\nprint(nums)"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        assert body["ok"] is True
        assert "[1, 2, 3]" in body["stdout"]
        assert body["total_steps"] >= 3

    # Two independent browser cookie jars stay isolated on different student profiles
    opener_a = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener_b = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    # Each browser loads "/" and receives its own archalearn_sid cookie
    opener_a.open(f"{server_url}/").read()
    opener_b.open(f"{server_url}/").read()

    opener_a.open(urllib.request.Request(
        f"{server_url}/api/students/switch",
        data=json.dumps({"student_id": "stu_shahid", "name": "Shahid"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    opener_b.open(urllib.request.Request(
        f"{server_url}/api/students/switch",
        data=json.dumps({"student_id": "stu_qa_beginner", "name": "QA Beginner"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    status_a = json.loads(opener_a.open(f"{server_url}/api/status").read().decode("utf-8"))
    status_b = json.loads(opener_b.open(f"{server_url}/api/status").read().decode("utf-8"))

    assert status_a["active_student"]["student_id"] == "stu_shahid"
    assert status_b["active_student"]["student_id"] == "stu_qa_beginner"


def test_students_endpoint_only_exposes_active_student(server_url):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener.open(f"{server_url}/").read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/switch",
        data=json.dumps({"student_id": "stu_qa_beginner", "name": "QA Beginner"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    students_payload = json.loads(opener.open(f"{server_url}/api/students").read().decode("utf-8"))
    assert students_payload["active_student_id"] == "stu_qa_beginner"
    assert len(students_payload["profiles"]) == 1
    assert students_payload["profiles"][0]["student_id"] == "stu_qa_beginner"


def test_session_cursor_resumes_exact_question_and_counts_wrong_attempts(server_url):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener.open(f"{server_url}/").read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/switch",
        data=json.dumps({"student_id": "stu_qa_beginner", "name": "QA Beginner"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    # Solve Q1 correctly -> resume cursor automatically moves to Q2 (index 1)
    res_q1 = json.loads(opener.open(urllib.request.Request(
        f"{server_url}/api/evaluate",
        data=json.dumps({
            "concept_id": "py.variables",
            "question_id": "q_var_01",
            "student_answer": "Python evaluates the right-hand side x + 1 first, computes the new integer, and rebinds label x to the new memory address.",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read().decode("utf-8"))
    assert res_q1["is_correct"] is True
    assert res_q1["wrong_attempts"] == 0
    assert res_q1["session_cursor"]["question_indexes"]["py.variables"] == 1

    # Submit 4 wrong answers on Q2 -> wrong_attempts reaches 4 (>3) cleanly while keeping cursor on index 1
    for expected_count in (1, 2, 3, 4):
        res_bad = json.loads(opener.open(urllib.request.Request(
            f"{server_url}/api/evaluate",
            data=json.dumps({
                "concept_id": "py.variables",
                "question_id": "q_var_02",
                "student_answer": "wrong answer placeholder",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )).read().decode("utf-8"))
        assert res_bad["is_correct"] is False
        assert res_bad["wrong_attempts"] == expected_count

    # Check /api/status preserves exact resume cursor across reload
    status = json.loads(opener.open(f"{server_url}/api/status").read().decode("utf-8"))
    cursor = status["session_cursor"]
    assert cursor["last_active_concept"] == "py.variables"
    assert cursor["question_indexes"]["py.variables"] == 1
    assert cursor["consecutive_failures"]["q_var_02"] == 4

    # Reset clears cursor cleanly
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()
    status_after = json.loads(opener.open(f"{server_url}/api/status").read().decode("utf-8"))
    assert status_after["session_cursor"]["question_indexes"] == {}


def test_relogin_recall_challenge_and_report_generation(server_url):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener.open(f"{server_url}/").read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/switch",
        data=json.dumps({"student_id": "stu_qa_beginner", "name": "QA Beginner"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    # Student studies q_var_01 today
    opener.open(urllib.request.Request(
        f"{server_url}/api/evaluate",
        data=json.dumps({
            "concept_id": "py.variables",
            "question_id": "q_var_01",
            "student_answer": "Python calculates x + 1 on the right first and rebinds x to the new memory address.",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    # When re-logging in via identify, recall_challenge is generated for what they studied today
    ident_res = json.loads(opener.open(urllib.request.Request(
        f"{server_url}/api/students/identify",
        data=json.dumps({"name": "QA Beginner"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read().decode("utf-8"))
    rc = ident_res.get("recall_challenge")
    assert rc is not None
    assert rc["concept_id"] == "py.variables"
    assert rc["attempts_today"] >= 1

    # Submitting the recall answer evaluates comprehension and generates full Markdown report
    recall_submit = json.loads(opener.open(urllib.request.Request(
        f"{server_url}/api/students/recall-submit",
        data=json.dumps({
            "concept_id": rc["concept_id"],
            "question_id": rc["question_id"],
            "question_prompt": rc["prompt"],
            "student_answer": "Each variable holds an independent reference; reassigning a does not mutate b.",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read().decode("utf-8"))
    assert recall_submit["success"] is True
    assert "report_summary" in recall_submit
    assert recall_submit["report_summary"]["audit_hash"]
    assert "Session Recall Summary" in recall_submit["report_markdown"]
    assert "Student Mastery Transcript" in recall_submit["report_markdown"]

    # After completing recall check, recall_challenge does not nag again until new study occurs
    status_after = json.loads(opener.open(f"{server_url}/api/status").read().decode("utf-8"))
    assert status_after["recall_challenge"] is None

    # Clean up test student state
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()


def test_white_box_mastery_execution_trace_and_temporal_decay(server_url):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    opener.open(f"{server_url}/").read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/switch",
        data=json.dumps({"student_id": "stu_qa_beginner", "name": "QA Beginner"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()
    opener.open(urllib.request.Request(
        f"{server_url}/api/students/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()

    # Submit executable Python code -> verify live execution_trace + white-box breakdown + temporal_forecast
    res = json.loads(opener.open(urllib.request.Request(
        f"{server_url}/api/evaluate",
        data=json.dumps({
            "concept_id": "py.variables",
            "question_id": "q_var_01",
            "student_answer": "x = 5\nx = x + 1",
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read().decode("utf-8"))
    mb = res.get("mastery_breakdown")
    assert mb is not None
    assert mb["cold_start"] is True
    assert mb["parameters"]["p_init"] == 0.15
    assert "score_tier" in mb
    et = res.get("execution_trace")
    assert et is not None and et["ok"] is True and len(et["steps"]) >= 2
    assert res["temporal_forecast"] is not None
    assert res["temporal_forecast"]["decayed_7d"] <= res["updated_mastery"]

    curr = json.loads(opener.open(f"{server_url}/api/curriculum").read().decode("utf-8"))
    var_node = next(c for c in curr["concepts"] if c["id"] == "py.variables")
    assert var_node["temporal_decay"] is not None
    assert var_node["temporal_decay"]["decayed_mastery_14d"] <= var_node["temporal_decay"]["decayed_mastery_7d"]

    opener.open(urllib.request.Request(
        f"{server_url}/api/students/reset",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )).read()
