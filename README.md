# ArchaLearn — AI-Powered Adaptive Learning Assistant (Intelligent Tutoring System)

ArchaLearn is an Intelligent Tutoring System (ITS) for foundational Python mastery, pairing a verified Subject Knowledge Base with an evidence-backed Student Epistemic State Engine across four completed milestones:

- **Milestone 1 — Concept Dependency DAG, Adaptive Mastery & Pedagogy**: Prerequisite DAG enforcing strict 70% mastery unlocks, Hybrid Bayesian Knowledge Tracing (BKT + EMA) with misconception penalties, Tutor Policy recommendations (`INTRODUCE`, `PRACTICE`, `REMEDIATE`, `COMPLETE`), Socratic Dialogue Lab with Correct-Answer-Trap & non-disclosure guardrails, zero-knowledge physical analogies, and Hardware RAM visualization.
- **Milestone 2 — Hybrid RAG, Socratic LLM Evaluator, AST Logic Verifier & Execution Tracer**: Hybrid retrieval combining 256-dim dense semantic embeddings with Okapi BM25 lexical scoring fused via Reciprocal Rank Fusion (`SemanticRAGService`), structured Pydantic evaluation (`LLMEvaluator`) with resilient offline rule/AST fallback, AST swap invariant verifier (`LogicVerifier`), sandboxed step-by-step Python execution tracer (`execution_tracer.py`), and SHA-256 tamper-verified academic transcripts (`MasteryReporter`).
- **Milestone 3 — Dynamic Knowledge Ingestion & pgvector Support**: Semantic heading-based Markdown & PDF chunking (`DocumentIngestionService`), boundary-aware concept auto-linking (`ConceptLinkerService`), clickable chunk citations, `SQLiteVectorStore` for zero-dependency local runs, and `PGVectorStore` DDL/HNSW cosine index support for PostgreSQL.
- **Milestone 4 — Curriculum Planner, DSR Ebbinghaus Decay & 30/60/10 Daily Engine**: Topological curriculum traversal (`ConceptGraphService`), FSRS-inspired DSR Difficulty/Stability/Retrievability forgetting-curve tracking (`SpacedRepetitionEngine`), strict 30% Review / 60% Frontier / 10% Synthesis daily study scheduling (`CurriculumPlanner`), and AST-verified multi-concept synthesis challenges.

---

## Setup Instructions

Requires **Python 3.10+** (verified on Python 3.13).

```powershell
python -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
```

On macOS/Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Optional Environment Variables
| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_API_KEY` | Enables live Google Gemini Socratic evaluation & embeddings (`GEMINI_MODEL` defaults to `gemini-1.5-flash`) | Unset (uses deterministic offline fallback) |
| `OPENAI_API_KEY` | Enables OpenAI-compatible evaluation (`OPENAI_BASE_URL`, `OPENAI_MODEL` configurable) | Unset (uses deterministic offline fallback) |
| `DATABASE_URL` / `PG_CONNECTION_STRING` | PostgreSQL connection string for `PGVectorStore` (`pgvector` + `psycopg`/`psycopg2`) | Unset (uses local SQLite) |
| `TUTOR_DB_PATH` | Override SQLite persistence file path (or `none` / `ephemeral` for in-memory) | `app/data/tutor_records.db` |

---

## Running the Web UI (Recommended)

Launch the threaded HTTP server and open the Codex-inspired studio workspace:

```powershell
& ".\.venv\Scripts\python.exe" run_codex_web_ui.py
```

Options:
- `run_codex_web_ui.py 8080` or `--port 8080` — Bind to a specific port (automatically falls back to an available port if busy).
- `--open` — Open `http://127.0.0.1:8000/` automatically in your default browser.

### Web UI Capabilities
- **Name Gate, Learner Profiles & Session Isolation**: Enter any name on startup to start a fresh 0% profile or resume saved mastery. Concurrent browsers receive isolated session cookies (`archalearn_sid`), and learners can switch profiles, reset progress to 0%, toggle **Grading Mode** (`LLM` / `Offline Fallback`), or switch between **Full Workspace** and **Focused Student** view in **Profile & Preferences**.
- **Lessons & Animated Concept Videos**: Every chapter (Chapters 1–8) plays question-specific animated visual explainers before prompting a Socratic question. Incorrect answers launch a targeted remedial animation, misconception diagnosis, transfer follow-up challenge, and step-by-step memory trace. Chapters 2–8 stay strictly locked until prerequisites reach 70% mastery.
- **Skill Map**: Clean topological progression grid showing `Ready to Learn`, `In Progress`, `Mastered`, and `Locked` status cards with smooth animated progress bars.
- **Daily Plan**: Generates the 30% Review / 60% Frontier / 10% Synthesis daily schedule, models FSRS-inspired DSR retention decay (`R(t) = exp(-t / S)`, difficulty `D`, optimal review interval), and verifies multi-concept Capstone Synthesis solutions with AST sandbox execution checks.
- **Tutor Chat**: Multi-turn Socratic dialogue across any selected concept with Correct-Answer-Trap probes and animated thinking dots.
- **Memory Lab & Live Python Code Tracer**: Features the 4-step RAM swap visualizer, the live swap AST checker, AND a **Step-by-Step Python Code Tracer** (`POST /api/memory/trace`) where students run beginner snippets (variables, lists, loops, functions) and scrub forward/backward across stack frames, heap objects, and stdout.
- **Study Notes & Transcript**: 1-click sample Markdown/PDF ingestion, Hybrid Search (`Dense + BM25 + RRF` score breakdown), clickable chunk citations, `pgvector` HNSW DDL viewer, and SHA-256 tamper-verified academic transcript exports.

---

## Interactive CLI Tutor

For the terminal-based Socratic experience:

```powershell
& ".\.venv\Scripts\python.exe" interactive_tutor.py
```

Built-in commands available at any prompt: `plan`, `analogy`, `memory`, `report`, `ingest <path>`, `restart`, `quit`.

---

## Milestone Verification Demos

Run any milestone demonstration script independently:

```powershell
& ".\.venv\Scripts\python.exe" run_milestone1_demo.py
& ".\.venv\Scripts\python.exe" run_milestone2_demo.py
& ".\.venv\Scripts\python.exe" run_milestone3_demo.py
& ".\.venv\Scripts\python.exe" run_milestone4_demo.py
```

---

## Running the Test Suite

```powershell
& ".\.venv\Scripts\python.exe" -m pytest -v
```

---

## Current Known Limitations

- **Offline Deterministic Mode Without API Keys**: When neither `GEMINI_API_KEY` nor `OPENAI_API_KEY` is set, Socratic evaluation and concept auto-linking operate deterministically via boundary-aware rubrics, misconception regex/trigger matching, and AST sandbox verification rather than live LLM generation.
- **Local SQLite Default Vector Storage**: `PGVectorStore` provides tested PostgreSQL `pgvector` DDL and SQL queries, while local execution uses SQLite (`chunk_embeddings` / `SQLiteVectorStore`) unless PostgreSQL + `pgvector` + `psycopg` are configured.
- **AST Execution Sandbox Guardrails**: `execution_tracer.py` intentionally restricts beginner Python tracing to foundational constructs (assignments, conditionals, `for`/`while` loops, lists/dicts/sets, basic `def` functions, `assert`, and safe container methods/builtins) with a hard execution step cap (`max_steps`), disallowing `import`, file I/O, networking, and arbitrary attributes for host security.
- **Stateless Serverless Note**: When deployed on ephemeral serverless targets (`api/index.py`), in-memory cookie session maps and temp SQLite writes do not persist across cold starts unless paired with external PostgreSQL storage (`DATABASE_URL`).

---

## Project Structure

```
mini/
├── api/
│   └── index.py                      # Vercel serverless adapter for /api/* routes
├── app/
│   ├── data/
│   │   ├── python_concepts.json      # 8-concept Python curriculum DAG
│   │   ├── python_knowledge.json     # Verified textbook & official documentation chunks
│   │   ├── curriculum_questions.json # Diagnostic questions, follow-ups, scaffolding steps
│   │   ├── beginner_analogies.json   # Physical mental models for all 8 concepts
│   │   ├── synthesis_challenges.json # Multi-concept capstone synthesis problems
│   │   └── sample_documents/         # Sample Markdown & PDF docs for Milestone 3 ingestion
│   ├── models/
│   │   ├── concept.py                # Concept, Misconception, KnowledgeChunk
│   │   ├── curriculum.py             # LearningFrontier, SessionGoal, DailySessionPlan
│   │   ├── evaluator.py              # LLMEvaluationRequest & LLMEvaluationResponse
│   │   ├── question.py               # Question, FollowupQuestion, ScaffoldStep
│   │   ├── rag.py                    # DocumentChunk, IngestionSummary, ConceptLinkageResult
│   │   └── student.py                # StudentProfile, ConceptMastery, AssessmentLog
│   ├── services/
│   │   ├── beginner_pedagogy.py      # Physical analogies & beginner briefings
│   │   ├── concept_graph.py          # DAG cycle validation, topological sort, frontier
│   │   ├── concept_linker.py         # LLM + boundary-aware chunk-to-DAG auto-linker
│   │   ├── curriculum_planner.py     # 30/60/10 daily session agenda builder
│   │   ├── document_ingestion.py     # Semantic heading chunker (Markdown & PDF)
│   │   ├── embedding_service.py      # Gemini, OpenAI, and Deterministic semantic embeddings
│   │   ├── execution_tracer.py       # AST-validated sandboxed step-by-step Python tracer
│   │   ├── knowledge_base.py         # Curated knowledge chunks & citation formatting
│   │   ├── lesson_content.py         # 8-chapter UI lesson metadata & code examples
│   │   ├── llm_client.py             # Gemini, OpenAI, and Mock LLM clients
│   │   ├── llm_evaluator.py          # Grounded Socratic evaluator + Socratic guardrails
│   │   ├── logic_verifier.py         # Sandboxed AST assignment & swap state verifier
│   │   ├── mastery_reporter.py       # SHA-256 fingerprint & Markdown transcript exporter
│   │   ├── memory_visualizer.py      # ASCII RAM compartment & list/stack diagrams
│   │   ├── question_service.py       # Boundary-aware rubric, follow-up & scaffold grading
│   │   ├── semantic_rag.py           # Hybrid (Dense + BM25 + RRF) RAG search & indexing
│   │   ├── spaced_repetition.py      # FSRS-inspired DSR difficulty/stability & decay engine
│   │   ├── student_repository.py     # SQLite persistence (profiles, mastery, logs, embeddings)
│   │   ├── student_state.py          # Hybrid BKT + EMA mastery & confidence calibration
│   │   └── tutor_coordinator.py      # Central pedagogical & RAG orchestration service
│   ├── static/
│   │   ├── index.html                # ArchaLearn Web UI layout & modals
│   │   ├── app.js                    # Client application controller (Milestones 1-4)
│   │   ├── animations.js             # Concept, Ch 1-8 per-question & remedial storyboards
│   │   └── styles.css                # Codex dark design system & scene animations
│   └── server.py                     # Threaded HTTP server & REST API endpoints
├── .planning/                        # GSD (Gravitas) roadmap & state records
├── tests/                            # Full automated unit & live HTTP integration test suite (378 tests)
├── interactive_tutor.py              # CLI Socratic tutor entrypoint
├── run_codex_web_ui.py               # Web UI launcher with port fallback
├── run_milestone1_demo.py            # Milestone 1 CLI demo
├── run_milestone2_demo.py            # Milestone 2 CLI demo
├── run_milestone3_demo.py            # Milestone 3 CLI demo
├── run_milestone4_demo.py            # Milestone 4 CLI demo
├── vercel.json                       # Deployment routing configuration
└── requirements.txt                  # Python package dependencies
```
