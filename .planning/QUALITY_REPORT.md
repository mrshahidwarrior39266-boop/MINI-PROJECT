# ArchaLearn Scrollytelling Quality Report

**Target:** `d:\OMNI RUSH\mini\index.html` (`http://127.0.0.1:8000/landing`)  
**Story Spine:** `d:\OMNI RUSH\mini\.planning\STORY_SPINE.md`  
**Local Server Support:** `d:\OMNI RUSH\mini\app\server.py` (`/landing`, `/libs/`, `/assets/`, preserving `/` -> `app/static/index.html`)  
**Static Libs:** `d:\OMNI RUSH\mini\libs\` (`gsap.min.js`, `ScrollTrigger.min.js`, `lenis.min.js`, `lenis.css`)

---

## 1. Visual & Interactive Verification Evidence
- **Browser QA Session:** Subagent `d1dd5276-fef1-4cd2-89c7-7f8cc744dfea` verified `http://127.0.0.1:8000/landing` at `1440x900` desktop and `375x812` mobile, plus navigation to `http://127.0.0.1:8000/app/` (`HTTP 200`, `0` console/runtime errors, `0` failed network requests).
- **Desktop Layout (`1440x900`):** Horizontal scroll delta `0` (`body` width `1424.8px <= 1440px`). Opening veil `#intro-veil` dismisses automatically without trapping input (`display: none`).
- **Mobile Layout (`375x812`):** Horizontal scroll delta `0` (`body` width `360px <= 375px`). After mobile polish pass, `#hero-cta` (`bottom = 711.28px`) clears `.pill-dock` (`top = 746.16px`) by `+34.89px` at `y = 0`.
- **Interactive Controls Tested:** `#hero-core` mode tabs (`RAM` -> `VIDEO` -> `RECALL` -> `RAM`) updated panel contents and `#hero-core-badge` (`AST SAFE`, `4-STEP FX`, `70% GATE`); `#sound-toggle` flipped `aria-pressed` cleanly between `false` (`SFX Off`) and `true` (`SFX On`).

---

## 2. 12-Dimension Rubric Audit

| # | Dimension | Score (1–5) | Evidence |
|---|---|---|---|
| 1 | **Felt argument** | 4 | Hero Core contrasts syntax drills against live memory allocation (`0x7F10`, `0x7F24`), backed by concrete ArchaLearn mechanisms (4-Step Video, 70% Gate, AST Sandbox). |
| 2 | **Structure & pacing** | 4 | Distinct 4-beat progression: fast auto-settling studio hero -> espresso arch transition -> long pinned story stage (`story-stage`) -> staggered 3-up workspace choice. |
| 3 | **Opening & closing** | 4 | Instant hero interaction without blocking progress loader; closes on direct 3-mode choice linking straight to `/app/` plus editorial strip. |
| 4 | **Signature moments** | 4 | Custom SVG curved `<textPath>` marquee arch + CSS-3D tilted Studio Core (`archalearn.core`) with live morphing telemetry states synced to scroll (`PHASE 01` -> `02` -> `03`). |
| 5 | **Motion craft** | 4 | Lenis smooth scrolling paired with scrubbed GSAP ScrollTrigger transitions (`scrub: 0.5–0.7`) and crisp `prefers-reduced-motion` bypass. |
| 6 | **Transitions** | 4 | Continuous background temperature shift (`#e5c5b2` clay -> `#f6ece7` cream) guided across the dark espresso arch ribbon. |
| 7 | **Typography** | 5 | Role-separated system: `Bricolage Grotesque` 800 (display mark), `Antonio` 700 (condensed headlines), `Plus Jakarta Sans` (body), `Caveat` (tilted margin callouts), `JetBrains Mono` (code/RAM cells). |
| 8 | **Composition, colour, light** | 4 | High-contrast `#462819` espresso ink on `#e5c5b2` / `#f6ece7` matte studio surfaces, orbital halo ring, directional shadows on Core bezel. |
| 9 | **Sound & interaction** | 4 | Opt-in WebAudio subtle chimes (`SFX Off` default), hover 3D tilt on desktop Core, sticky bottom pill dock active section highlight. |
| 10 | **Performance & robustness** | 4 | Self-hosted `gsap`, `ScrollTrigger`, and `lenis` in `/libs/`; zero WebGL GPU overhead; pure DOM/CSS/SVG motion. (*Not verified*: low-end mobile 4x CPU throttle profile.) |
| 11 | **Accessibility** | 4 | `prefers-reduced-motion: reduce` disables veil & transforms cleanly; visible focus outlines; semantic `<nav>`, `role="tablist"`, `aria-selected`, `aria-pressed`. |
| 12 | **Originality** | 4 | Adapted reference product-story composition into an interactive Python memory studio Core with zero decorative emojis (`🚀`/`🎉` avoided) and factual domain copy. |

---

## 3. Blind Tests & Reference Comparison

| Test / Dimension | Result / Comparison |
|---|---|
| **Mute test** | Passes completely; audio is strictly opt-in feedback, typography and spatial motion carry the full story. |
| **Five-second hero test** | Immediately communicates `archalearn.`, `LOGIC MEETS CLARITY.`, and interactive `RAM` / `VIDEO` / `RECALL` proof inside the tilted Core. |
| **Reduced-motion test** | Verified CSS & JS guards (`prefers-reduced-motion: reduce`) bypass veil and continuous transforms while retaining full section visibility. |
| **Comparison vs Reference (`ref.mp4`)** | Matches warm clay-to-cream palette inversion, curved espresso arch, pinned center artifact with tilted `#e9c8b6` flank cards, `Caveat` pointers, and floating pill dock; adapts central bottle into an interactive Python Core. |

---

## 4. Three Honest Weaknesses & Revision Log

1. **Revision Loop 1 Applied — Intro veil timing overlap:** First capture at `t ~ 1.2s` caught `#intro-veil`'s centered wordmark mid-fade behind `#hero-core`. Fixed by moving `#intro-mark` to align with the top header wordmark and shortening auto-dismissal (`260ms` start + `380ms` cleanup), verified resolved in `hero_fixed_1440.png`.
2. **Revision Loop 2 Applied — Mobile `375x812` dock clearance:** Initial mobile capture showed `#hero-cta` tucked under `.pill-dock` at `y = 0`. Compacted mobile `.core-stage-anchor` (`274px`) and `.studio-core` (`214px`) spacing, restoring `+34.89px` vertical clearance above `.pill-dock`.
3. **Remaining Limitations:**
   - Local `http://127.0.0.1:8000/` still serves `app/static/index.html` by design to preserve existing `tests/test_codex_web_server_live.py::test_static_html` expectations, while `/landing` previews root `index.html` locally (and Vercel `/` serves root `index.html`).
   - Low-end mobile CPU `4x` throttle timing (`FPS` telemetry trace) was not measured with Chrome Performance profiler.
   - `LAndingpage/` legacy Three.js valley directory remains on disk untouched until cleanup/deployment is requested.
