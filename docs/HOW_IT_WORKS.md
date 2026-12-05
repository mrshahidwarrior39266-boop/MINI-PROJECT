# How ArchaLearn Works — Complete Guide & Technical Glossary

ArchaLearn is an **Intelligent Tutoring System (ITS)** built to teach beginner Python through visual memory execution instead of rote syntax memorization. Instead of giving Pass/Fail answers or hiding behind black-box math, it shows *how* code runs in memory, diagnoses *why* a mistake happened, tracks mastery with transparent math, and schedules reviews before you forget.

---

## 1. The Simple Flow (From Start to Mastery)

```mermaid
flowchart TD
  Landing["Landing Page (index.html at /)"] --> Launch["Click Launch Tutor (/app/)"]
  Launch --> Identify["Name Sign-In & Session Resume (app/server.py)"]
  Identify --> CheckRecall{"Studied Earlier?"}
  CheckRecall -- "Yes" --> RecallQuiz["Spaced Recall Check & Report (recall_challenge)"]
  CheckRecall -- "No" --> Lessons["Lessons & 4-Step Concept Explainer (animations.js)"]
  RecallQuiz --> Lessons
  Lessons --> Submit["Student Submits Answer or Python Code"]
  Submit --> Sandbox["AST Safety Check + sys.settrace Execution"]
  Submit --> Evaluator["RAG Lookup + Socratic Evaluator"]
  Sandbox --> Results["Live Python Trace + Feedback Card"]
  Evaluator --> BKT["White-Box Hybrid BKT + EMA + Penalty"]
  BKT --> SQLite["SQLite Persistent State + SHA-256 Ledger"]
  SQLite --> Decay["Ebbinghaus Forgetting Curve (SpacedRepetitionEngine)"]
  Decay --> DAG["70% Mastery Gate unlocks Next Chapter in Skill Map"]
  Decay --> Plan["30/60/10 Daily Plan (CurriculumPlanner)"]
```

### What Happens in Plain English
1. **You enter from the editorial landing page** (`/`) and click **Launch Tutor** to open the workspace (`/app/`).
2. **You enter your name.** If you are new, you start cleanly at `0%`. If you studied before, ArchaLearn picks up from your exact last question index (never resetting to Question 1) and checks whether you remember what you learned earlier, creating a session recall report.
3. **You watch before typing.** Each of the 8 chapters (`Variables` through `Functions`) and each of the 11 questions includes an animated 4-scene visual Concept Explainer showing what happens in RAM.
4. **You answer—in plain words or Python code.**
   - If you submit Python code, ArchaLearn safely validates and executes it step-by-step, printing every line's variables right below your answer.
   - If you get it wrong, ArchaLearn diagnoses the exact misconception, plays a remedial animation, and asks a follow-up repair question. After 3 wrong tries, it unlocks **Guided Recovery Mode** to demonstrate the working solution step-by-step. You can also **Reattempt** completed questions anytime.
5. **Your mastery updates transparently.** Every score (`0%` to `100%`, including partial credit) updates your chapter mastery using an auditable white-box math trace—so you unlock the next chapter once a prerequisite hits **70% mastery**.
6. **Memory decay schedules timely review.** As days pass without practice, your predicted retention decays naturally along a forgetting curve, automatically surfacing topics back into your **Daily Study Plan** before you forget them.

---

## 2. Inside the App UI: The 8 Workspaces

| Tab / View | Purpose | Powered By |
|---|---|---|
| **Overview** | Starting dashboard showing your active target concept and quick jump cards. | [app/static/index.html](file:///d:/OMNI%20RUSH/mini/app/static/index.html) |
| **Lessons** | Question-level 4-scene Concept Explainers, Socratic Practice checkpoints, Live Trace on submitted code, White-Box Math card, Follow-up repair, and 3-miss Walkthrough. | [animations.js](file:///d:/OMNI%20RUSH/mini/app/static/animations.js), [app.js](file:///d:/OMNI%20RUSH/mini/app/static/app.js) |
| **Skill Map** | Shows all 8 Python chapters in prerequisite order, locking rules (`70%` gate), and an interactive **Decay Horizon** simulator (`Today`, `+3d`, `+7d`, `+14d`). | [concept_graph.py](file:///d:/OMNI%20RUSH/mini/app/services/concept_graph.py), [spaced_repetition.py](file:///d:/OMNI%20RUSH/mini/app/services/spaced_repetition.py) |
| **Daily Plan** | Generates a personalized 10-item workout partitioned into **30% Review**, **60% Frontier Learning**, and **10% Multi-Concept Synthesis**. | [curriculum_planner.py](file:///d:/OMNI%20RUSH/mini/app/services/curriculum_planner.py) |
| **Tutor Chat** | Interactive Socratic chat grounded in your current concept and misconception history. | [llm_evaluator.py](file:///d:/OMNI%20RUSH/mini/app/services/llm_evaluator.py) |
| **Memory Lab** | Interactive step-by-step Variable Swap Visualizer (`a`, `b`, `temp`), Swap Sandbox (`temp = x`), and Live Step-by-Step Python Code Tracer. | [execution_tracer.py](file:///d:/OMNI%20RUSH/mini/app/services/execution_tracer.py), [logic_verifier.py](file:///d:/OMNI%20RUSH/mini/app/services/logic_verifier.py) |
| **Study Notes** | Searchable knowledge notes plus PDF/Markdown document upload that links new readings to curriculum concepts. | [document_ingestion.py](file:///d:/OMNI%20RUSH/mini/app/services/document_ingestion.py), [semantic_rag.py](file:///d:/OMNI%20RUSH/mini/app/services/semantic_rag.py) |
| **Transcript** | Read-only audit history of your assessments and SHA-256 verification seal. | [mastery_reporter.py](file:///d:/OMNI%20RUSH/mini/app/services/mastery_reporter.py) |

---

## 3. Technical Glossary: Abbreviations, Full Forms & Why We Use Them

### A. Student Modeling & Cognitive Math

| Term / Acronym | Full Form | How It Works in ArchaLearn | Why We Use It |
|---|---|---|---|
| **ITS** | **Intelligent Tutoring System** | Coordinates domain concepts, student knowledge state, and adaptive feedback ([tutor_coordinator.py](file:///d:/OMNI%20RUSH/mini/app/services/tutor_coordinator.py)). | Adapts instruction automatically to each learner's frontier and mistakes instead of showing fixed pages. |
| **BKT** | **Bayesian Knowledge Tracing** | Parametric model using `p_init = 0.15`, `p_transit = 0.20`, `p_slip = 0.10`, `p_guess = 0.22` in [student_state.py](file:///d:/OMNI%20RUSH/mini/app/services/student_state.py). | Works accurately from attempt #1 with zero historical dataset and explains every mastery change mathematically—unlike neural black boxes. |
| **EMA** | **Exponential Moving Average** | Blends new continuous scores (`0.0–1.0`) with prior mastery (`alpha = 0.35`, weighted `0.35 * BKT + 0.65 * EMA` minus `0.12` per active misconception). | Allows non-binary **partial credit** (rather than strict pass/fail) while staying responsive to recent performance. |
| **DSR / FSRS** | **Difficulty, Stability, Retrievability / Free Spaced Repetition Scheduler** | `SpacedRepetitionEngine` estimates Difficulty $D \in [0.1, 1.0]$ and Memory Stability $S$ (in days) in [spaced_repetition.py](file:///d:/OMNI%20RUSH/mini/app/services/spaced_repetition.py). | Adjusts review intervals based on *how hard* a concept was for a student rather than repeating everything at fixed intervals. |
| **Ebbinghaus Decay** | **Exponential Forgetting Curve** ($M_{eff} = M_0 \cdot e^{-\Delta t / S}$) | Decays raw mastery $M_0$ over elapsed time $\Delta t$ relative to memory stability $S$. | Standard BKT assumes you never forget; adding temporal decay predicts when mastery drops below `70%` and schedules timely review. |
| **DAG** | **Directed Acyclic Graph** | `ConceptGraphService` links the 8 Python units (`Variables -> Data Types -> Operators -> Conditionals -> Lists -> For Loops -> While Loops -> Functions`). | Enforces prerequisite order cleanly without circular dependencies (`70%` mastery gate prevents guessing ahead with gaps). |

### B. Code Safety, Execution & Verification

| Term / Acronym | Full Form | How It Works in ArchaLearn | Why We Use It |
|---|---|---|---|
| **AST** | **Abstract Syntax Tree** | Python's built-in `ast` module parses student code and checks every node against `_ALLOWED_AST_NODES` and `_SAFE_ATTRIBUTES` ([execution_tracer.py](file:///d:/OMNI%20RUSH/mini/app/services/execution_tracer.py)). | Blocks dangerous imports, file I/O, or arbitrary system calls *before* executing student code, and lets `logic_verifier.py` verify structure instead of fragile regex checks. |
| **`sys.settrace()`** | **Python Runtime Trace Hook** | Hooks into CPython line/return events inside `trace_python_execution()` to snapshot variables, hex memory `id()` addresses, types, and `stdout`. | Lets beginners actually see how Python rebinds variables step-by-step in memory—powers both `Memory Lab` and inline `Lessons` code traces. |
| **RAM** | **Random Access Memory (Simulated Visualizer)** | Visualized conceptually using named boxes, types, byte estimates, and memory addresses (`0x7ffe10`, `0x7ffe18`, `0x7ffe20`). | Helps students separate a variable's *label* from its *object in memory* (e.g., why `temp = x` prevents data loss during swaps). |

### C. Knowledge Retrieval, Grading & Integrity

| Term / Acronym | Full Form | How It Works in ArchaLearn | Why We Use It |
|---|---|---|---|
| **RAG** | **Retrieval-Augmented Generation** | `SemanticRAGService` retrieves grounded Python reference chunks by cosine similarity and cites `chunk_id`s in feedback ([semantic_rag.py](file:///d:/OMNI%20RUSH/mini/app/services/semantic_rag.py)). | Grounds tutor explanations in verified curriculum chunks instead of letting an AI invent Python rules. |
| **LLM** | **Large Language Model** | Optional conversational evaluator in `llm_client.py` paired with deterministic rubric fallback (`rule_fallback` mode). | Supports natural-language answers when an API key is configured, while guaranteeing 100% deterministic offline operation when offline or without keys. |
| **pgvector** | **PostgreSQL Vector Extension** | Listed in [requirements.txt](file:///d:/OMNI%20RUSH/mini/requirements.txt) and integrated via [vector_store.py](file:///d:/OMNI%20RUSH/mini/app/services/vector_store.py) alongside local SQLite vector caching. | Enables scalable dense vector similarity search for study documents and curriculum chunks. |
| **pypdf** | **Python PDF Library** | Parses uploaded PDF study materials into text chunks during ingestion ([document_ingestion.py](file:///d:/OMNI%20RUSH/mini/app/services/document_ingestion.py)). | Allows learners to import course PDFs directly into `Study Notes` so the tutor can link and cite them. |
| **SHA-256** | **Secure Hash Algorithm 256-bit** | `MasteryReporter.compute_audit_hash` generates a cryptographic fingerprint across student profile, mastery, and assessment records. | Provides tamper-evident verification of a learner's transcript seal in the sidebar and `Transcript` view. |

### D. Storage, Backend API & Data Validation

| Term / Acronym | Full Form | How It Works in ArchaLearn | Why We Use It |
|---|---|---|---|
| **SQLite + ACID** | **Atomicity, Consistency, Isolation, Durability** | Embedded relational database (`tutor_records.db`) managed by [student_repository.py](file:///d:/OMNI%20RUSH/mini/app/services/student_repository.py) with foreign keys enabled. | Stores student profiles, mastery maps, session resume cursors, wrong-attempt counters, and assessment logs reliably without running an external DB server (copies cleanly to `/tmp` on Vercel serverless). |
| **Pydantic** | **Python Data Validation Library** | Defines strict schemas in `app/models/` (`StudentProfile`, `ConceptMastery`, `LLMEvaluationResponse`, `DailySessionPlan`, etc.). | Catches malformed requests or invalid state early and keeps API contracts type-safe. |
| **REST API + JSON** | **Representational State Transfer Application Programming Interface + JavaScript Object Notation** | Python `ThreadingMixIn` HTTP server ([app/server.py](file:///d:/OMNI%20RUSH/mini/app/server.py)) exposes routes like `/api/status`, `/api/curriculum`, `/api/evaluate`, `/api/session-plan`, and `/api/trace`. | Keeps backend logic cleanly decoupled from the browser UI and deploys both locally (`run_codex_web_ui.py`) and as a serverless adapter ([api/index.py](file:///d:/OMNI%20RUSH/mini/api/index.py)) on Vercel. |

### E. Frontend UI, Motion & Quality Assurance

| Term / Acronym | Full Form | How It Works in ArchaLearn | Why We Use It |
|---|---|---|---|
| **UI / UX** | **User Interface / User Experience** | Built cleanly across the landing page ([index.html](file:///d:/OMNI%20RUSH/mini/index.html)) and Studio App ([app/static/index.html](file:///d:/OMNI%20RUSH/mini/app/static/index.html)) using **HTML5**, **CSS3**, **Tailwind CSS**, and vanilla **JavaScript**. | Avoids heavy frontend build steps—fast to load, instant DOM control, and trivial to host statically. |
| **GSAP + ScrollTrigger** | **GreenSock Animation Platform + ScrollTrigger Plugin** | Self-hosted in `/libs/` (`gsap.min.js`, `ScrollTrigger.min.js`) to scrub the curved marquee arch, background clay-to-cream transition, and pinned Core states on the landing page. | Delivers smooth 60fps scroll choreography while gracefully honoring `prefers-reduced-motion`. |
| **Lenis** | **Smooth Scroll Library** | Self-hosted in `/libs/lenis.min.js` on the landing page for smooth anchor scrolling synced with ScrollTrigger. | Matches studio scroll momentum cleanly across trackpads and scroll wheels. |
| **SVG** | **Scalable Vector Graphics** | Used for the morphing moon-mask/8-ray sun theme icon, curved marquee `<textPath>`, Memory Lab pointer arcs (`mem-arrow-draw`), and handwritten callout arrows. | Vector crisp at every resolution, tiny file size, and animatable directly with CSS without image loading delays or emoji clutter. |
| **View Transitions API** | **Browser Native Root View Transition (`document.startViewTransition`)** | Captures snapshots of the old and new themes and expands `::view-transition-new(root)` with a radial `clip-path: circle(...)` from the theme toggle button ([app.js](file:///d:/OMNI%20RUSH/mini/app/static/app.js#L2925-L2972)). | Gives seamless circular dark/light theme switches with a clean CSS fade fallback if unsupported. |
| **pytest** | **Python Testing Framework** | Automated test suite in `tests/` validating BKT math, DSR forgetting intervals, AST safety, API endpoints, and resume/recall workflows. | Ensures changes never break existing milestones or API guarantees (`382` automated tests verified). |

---

## 4. Exact Numbers & Formulas to Remember for Demos / Vivas

1. **Mastery Unlock Threshold:** **`70%`** (`0.70`) — A chapter must reach `70%` mastery before dependent chapters unlock in the **DAG**.
2. **White-Box Mastery Update Formula:**
   - **BKT Posterior + Transition** (`p_init = 0.15`, `p_transit = 0.20`, `p_slip = 0.10`, `p_guess = 0.22`)
   - **Continuous Blend:** `0.35 * BKT_next + 0.65 * EMA_next` (with `EMA alpha = 0.35`)
   - **Misconception Penalty:** `-0.12` (`-12%`) per detected cognitive bug
3. **Ebbinghaus Forgetting Curve:** $M_{eff} = M_0 \cdot e^{-\Delta t / S}$, where $M_0$ is raw mastery, $\Delta t$ is days since practice, and $S$ is memory stability in days.
4. **Daily Study Plan Ratio:** **`30%` Spaced Review + `60%` Active Frontier + `10%` Multi-Concept Synthesis**.
5. **3-Miss Rule:** On a wrong answer, ArchaLearn plays the remedial video and presents a follow-up question; after **3 wrong attempts**, **Guided Recovery Mode** reveals the worked solution, live tracer walkthrough, and guided practice option.
