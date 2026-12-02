# ArchaLearn Roadmap (GSD Tracked)

## Completed Core Milestones
- **Milestone 1**: Concept Graph DAG, Beginner Pedagogy, Socratic Evaluator & Logic Verifier
- **Milestone 2**: SQLite Persistence, Dense RAG, Live Audit Ledger (SHA-256)
- **Milestone 3**: Markdown & PDF Document Ingestion, Concept Linker, pgvector Schema
- **Milestone 4**: Ebbinghaus Spaced Repetition, 30/60/10 Daily Session Planner, Capstone Synthesis

## Phase 5: Research-Backed Accuracy & Student Experience Upgrades (Completed)
1. **Hybrid RAG (`BM25 + Dense Cosine + Reciprocal Rank Fusion`)** in `app/services/semantic_rag.py` and regex-boundary precision in `app/services/concept_linker.py`.
2. **Hybrid BKT Latent Mastery + FSRS-inspired DSR Spaced Repetition** in `app/services/student_state.py` and `app/services/spaced_repetition.py`.
3. **Socratic Guardrails** (Correct-Answer-Trap follow-up probe & non-disclosure prompting) in `app/services/llm_evaluator.py`.
4. **AST-Validated Sandboxed Python Execution Tracer** (`app/services/execution_tracer.py` + `POST /api/memory/trace`) + live time-travel debugger in `Memory Lab` + execution verification in Capstone Synthesis.
5. **Question-Specific Interactive Video Storyboards** for Chapters 3–8 (`app/static/animations.js`).
6. **Per-Browser Session Cookie Isolation (`archalearn_sid`)** in `app/server.py` + **Focused Student View Mode** toggle in `app/static/index.html` & `app/static/app.js`.

## Phase 6: Core UX Fixes — Resume Cursor, >3 Wrong Attempts Recovery, Student Privacy (Completed)
1. **Exact Question Resumption (`session_cursors`)**: Wired SQLite `session_cursors` (`POST /api/students/cursor`, `/api/status`, `/api/evaluate`, and `app.js`) so resuming or switching back restores `last_active_concept` and exact `question_indexes[concept_id]`.
2. **>3 Wrong Attempts Escalation Ladder**: Tracked persistent `consecutive_failures[question_id]` across attempts: Attempt 2 unlocks hints, Attempt 3 flags final independent try, and Attempt 4+ (`> 3`) triggers Guided Breakthrough Mode (worked mechanism, 1-click Live Tracer launch, practice helper, or continue).
3. **Current-Student Privacy**: Scoped `GET /api/students` and `#studentModal` strictly to the current active learner's status card with a clean Switch Learner Account action via the Name Gate (no listing other learners' names).

## Phase 7: Zero-Emoji Unslop, Reattempt Flow, Responsive + Dark/Light Theme, Re-Login Recall & Report
1. Stripped every decorative AI-slop sticker/emoji across `index.html`, `animations.js`, and `app.js`.
2. Added `reattemptCurrentQuestion()` & **Reattempt Question** control inside solved/wrong feedback cards.
3. Made header navigation, mobile Chapters drawer (`toggleMobileChaptersDrawer()`), Name Gate, modals, and grids responsive across mobile (`375px`), tablet (`768px`), and desktop (`1280px`).
4. Added smooth CSS-variable **Dark / Light Theme Toggle** (`toggleTheme()`, `html.theme-light`) with animated Sun/Moon icon rotation (`themeIconPop`).
5. Added **Re-Login Today Recall Check & Report Generator** (`get_today_recall_challenge`, `POST /api/students/recall-submit`, `#recallModal`).
