/**
 * Codex Tutor — Client Application Controller
 * Orchestrates all 4 Milestones with strict chapter locking and animated explainer videos.
 * - Milestone 1: Socratic Diagnostic Dialogue & Misconception Lab, Hardware RAM Visualizer
 * - Milestone 2: Cryptographic SHA-256 Assessment Ledger Audit
 * - Milestone 3: Dynamic Knowledge Ingestion & Dense Vector RAG with Citations
 * - Milestone 4: Curriculum DAG Topological Sort, Kahn's Frontier, 30/60/10 Daily Planner
 */

const state = {
  activeView: 'home',
  activeConcept: 'py.variables',
  activeStudent: null,
  curriculum: [],
  frontier: { ready: [], in_progress: [], mastered: [], locked: [] },
  masteryThreshold: 0.70,
  recommendation: null,
  lastCertificateData: null,
  _syncInFlight: false,
  evaluatorMode: 'rule_fallback',
  llmAvailable: false,
  lessons: {},
  auditHash: '',
  swapStep: 1,
  socraticChat: [],
  socraticConcept: null,
  socraticQuestion: '',
  conceptQuestions: [],
  currentQuestionIdx: 0,
  sessionCursor: { question_indexes: {}, consecutive_failures: {}, last_active_concept: null },
  loadedSamplePdf: null,
};

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function showToast(message, tone = 'info') {
  const container = document.getElementById('toast-container');
  if (!container) return;
  const palette = {
    success: 'bg-emerald-950/90 border-emerald-500/50 text-emerald-200',
    warning: 'bg-amber-950/90 border-amber-500/50 text-amber-200',
    error: 'bg-rose-950/90 border-rose-500/50 text-rose-200',
    info: 'bg-[#1c1d24]/95 border-cyan-500/40 text-cyan-100',
  }[tone] || 'bg-[#1c1d24]/95 border-codex-border text-zinc-100';

  const toast = document.createElement('div');
  toast.className = `toast-enter pointer-events-auto px-3.5 py-2 rounded-xl border backdrop-blur-md shadow-xl text-xs font-sans flex items-center space-x-2 max-w-xs ${palette}`;
  toast.innerText = message;
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.transition = 'opacity 0.25s ease, transform 0.25s ease';
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(12px)';
    setTimeout(() => toast.remove(), 260);
  }, 3000);
}

async function copyTextWithFeedback(text, btnEl, defaultText) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
  } catch (err) {
    const helper = document.createElement('textarea');
    helper.value = text;
    helper.setAttribute('readonly', '');
    helper.style.position = 'fixed';
    helper.style.opacity = '0';
    document.body.appendChild(helper);
    helper.select();
    document.execCommand('copy');
    document.body.removeChild(helper);
  }
  showToast('Copied to clipboard!', 'success');
  if (btnEl) {
    const orig = defaultText || btnEl.innerText;
    btnEl.innerText = '✓ Copied!';
    setTimeout(() => { btnEl.innerText = orig; }, 1600);
  }
}

// ---------------------------------------------------------------------------
// 1. INITIALIZATION & LIFECYCLE
// ---------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', () => {
  applySavedTheme();
  initNameGate();
  updateNavPillIndicator(state.activeView || 'home', true);
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => updateNavPillIndicator(state.activeView || 'home', true));
  }
  window.addEventListener('resize', () => updateNavPillIndicator(state.activeView || 'home', true));
});

let currentAuthMode = 'login';

function setAuthMode(mode) {
  currentAuthMode = mode === 'register' ? 'register' : 'login';
  const isReg = currentAuthMode === 'register';
  const loginTab = document.getElementById('auth-tab-login');
  const regTab = document.getElementById('auth-tab-register');
  const nameGroup = document.getElementById('auth-fullname-group');
  const pwHint = document.getElementById('auth-password-hint');
  const pwInput = document.getElementById('auth-password-input');
  const submitBtn = document.getElementById('name-gate-submit');
  const switchHint = document.getElementById('auth-switch-hint');
  const errEl = document.getElementById('name-gate-error');

  if (errEl) errEl.classList.add('hidden');
  if (loginTab) {
    loginTab.className = isReg
      ? 'py-1.5 rounded-md text-codex-secondary hover:text-white transition cursor-pointer'
      : 'py-1.5 rounded-md bg-white text-black font-semibold transition cursor-pointer';
  }
  if (regTab) {
    regTab.className = isReg
      ? 'py-1.5 rounded-md bg-white text-black font-semibold transition cursor-pointer'
      : 'py-1.5 rounded-md text-codex-secondary hover:text-white transition cursor-pointer';
  }
  if (nameGroup) nameGroup.classList.toggle('hidden', !isReg);
  if (pwHint) pwHint.classList.toggle('hidden', !isReg);
  if (pwInput) pwInput.setAttribute('autocomplete', isReg ? 'new-password' : 'current-password');
  if (submitBtn) submitBtn.innerText = isReg ? 'Create Account & Start' : 'Sign In';
  if (switchHint) {
    switchHint.innerHTML = isReg
      ? 'Already have an account? <button type="button" onclick="setAuthMode(\'login\')" class="text-cyan-400 hover:underline cursor-pointer">Sign In</button>'
      : 'New here? <button type="button" onclick="setAuthMode(\'register\')" class="text-cyan-400 hover:underline cursor-pointer">Create an account</button>';
  }
  const focusEl = isReg
    ? document.getElementById('auth-fullname-input')
    : document.getElementById('auth-username-input');
  if (focusEl) focusEl.focus();
}

function toggleAuthPasswordVisibility(btnEl) {
  const pwInput = document.getElementById('auth-password-input');
  if (!pwInput) return;
  const showing = pwInput.type === 'text';
  pwInput.type = showing ? 'password' : 'text';
  if (btnEl) btnEl.innerText = showing ? 'Show' : 'Hide';
}

function initNameGate() {
  const usernameInput = document.getElementById('auth-username-input');
  if (!usernameInput) {
    // Keep the app usable if an older cached HTML shell is served.
    initializeApp();
    return;
  }
  setAuthMode('login');
}

function snapshotStorageKey(identifier) {
  const idVal = identifier || state.activeStudent?.username || state.activeStudent?.student_id || '';
  const norm = String(idVal).trim().toLowerCase();
  if (!norm) return null;
  return `archalearn_snapshot_u_${norm.replace(/[^a-z0-9_.-]+/g, '_')}`;
}

function loadClientSnapshot(identifier) {
  try {
    const key = snapshotStorageKey(identifier);
    if (!key) return null;
    const raw = localStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return (parsed && typeof parsed === 'object') ? parsed : null;
  } catch (e) {
    return null;
  }
}

function saveClientSnapshot() {
  try {
    const key = snapshotStorageKey(state.activeStudent?.username || state.activeStudent?.student_id);
    if (!key || !Array.isArray(state.curriculum) || state.curriculum.length === 0) return;
    const masteryMap = {};
    let totalAttempts = 0;
    for (const c of state.curriculum) {
      const m = Number(c.mastery || 0);
      const a = Number(c.attempts_count || 0);
      if (m > 0 || a > 0) {
        masteryMap[c.id] = {
          mastery: m,
          confidence: Number(c.confidence || (a > 0 ? Math.min(0.99, 1 - Math.exp(-0.45 * a)) : 0)),
          attempts_count: a,
          success_count: Number(c.success_count || 0),
          active_misconceptions: Array.isArray(c.active_misconceptions) ? c.active_misconceptions : [],
        };
        totalAttempts += a;
      }
    }
    if (totalAttempts === 0) return;
    localStorage.setItem(key, JSON.stringify({
      saved_at: Date.now(),
      mastery_map: masteryMap,
      cursor: state.sessionCursor || null,
    }));
  } catch (e) {
    // Ignore storage quota errors
  }
}

function clearClientSnapshot(identifier) {
  try {
    const key = snapshotStorageKey(identifier);
    if (key) localStorage.removeItem(key);
  } catch (e) {}
}

function applyImmediateEvalFrontier(result) {
  if (result && result.frontier && typeof result.frontier === 'object') {
    state.frontier = {
      ready: Array.isArray(result.frontier.ready) ? result.frontier.ready : [],
      in_progress: Array.isArray(result.frontier.in_progress) ? result.frontier.in_progress : [],
      mastered: Array.isArray(result.frontier.mastered) ? result.frontier.mastered : [],
      locked: Array.isArray(result.frontier.locked) ? result.frontier.locked : [],
    };
  }
  if (result && result.mastery_map && typeof result.mastery_map === 'object' && Array.isArray(state.curriculum)) {
    const thr = Number(state.masteryThreshold || 0.70);
    state.curriculum.forEach(c => {
      if (Object.prototype.hasOwnProperty.call(result.mastery_map, c.id)) {
        const nextM = Number(result.mastery_map[c.id] || 0);
        c.mastery = Math.round(nextM * 100) / 100;
        c.attempts_count = Math.max(Number(c.attempts_count || 0), nextM > 0 ? 1 : 0);
        if (nextM >= thr) c.status = 'mastered';
        else if (nextM > 0) c.status = 'in_progress';
      }
      if (state.frontier) {
        c.is_locked = Array.isArray(state.frontier.locked) && state.frontier.locked.includes(c.id);
      }
    });
    saveClientSnapshot();
  }
}

async function submitAuthGate() {
  const isReg = currentAuthMode === 'register';
  const fullNameEl = document.getElementById('auth-fullname-input');
  const usernameEl = document.getElementById('auth-username-input');
  const passwordEl = document.getElementById('auth-password-input');
  const error = document.getElementById('name-gate-error');
  const button = document.getElementById('name-gate-submit');

  const fullName = fullNameEl ? fullNameEl.value.trim() : '';
  const username = usernameEl ? usernameEl.value.trim().toUpperCase() : '';
  if (usernameEl) usernameEl.value = username;
  const password = passwordEl ? passwordEl.value : '';
  const vtuUsnRegex = /^[1-4][A-Z]{2}\d{2}[A-Z]{2}\d{3}$/;

  const showError = (message, focusEl) => {
    if (error) {
      error.innerText = message;
      error.classList.remove('hidden');
    }
    if (focusEl) focusEl.focus();
  };

  if (isReg && !fullName) {
    showError('Please enter your full name (used on your Official Certificate).', fullNameEl);
    return;
  }
  if (!username) {
    showError('Please enter your VTU USN (e.g. 2AV23CS001).', usernameEl);
    return;
  }
  if (!vtuUsnRegex.test(username)) {
    showError('Invalid VTU USN format. Use 10 characters like 2AV23CS001.', usernameEl);
    return;
  }
  if (!password) {
    showError('Please enter your password.', passwordEl);
    return;
  }
  if (isReg && password.length < 6) {
    showError('Password must be at least 6 characters long.', passwordEl);
    return;
  }

  if (error) error.classList.add('hidden');
  if (button) {
    button.disabled = true;
    button.innerText = isReg ? 'Creating Account...' : 'Signing In...';
  }

  try {
    const endpoint = isReg ? '/api/auth/register' : '/api/auth/login';
    const payload = isReg
      ? { full_name: fullName, username, password }
      : { username, password, client_snapshot: loadClientSnapshot(username) };

    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.message || (isReg ? 'Could not create account.' : 'Could not sign in.'));
    }

    if (passwordEl) passwordEl.value = '';
    hideModal('nameGateModal');
    await initializeApp();
    if (!data.created && data.recall_challenge) {
      maybeShowRecallModal(data.recall_challenge);
    }
  } catch (err) {
    showError(err.message || (isReg ? 'Could not create account.' : 'Could not sign in.'));
  } finally {
    if (button) {
      button.disabled = false;
      button.innerText = isReg ? 'Create Account & Start' : 'Sign In';
    }
  }
}

async function submitNameGate() {
  return submitAuthGate();
}

async function initializeApp() {
  await fetchSystemStatus();
  await fetchCurriculum();

  const savedConcept = state.sessionCursor?.last_active_concept;
  const recConcept = state.recommendation?.target_concept_id;
  if (savedConcept && !isConceptLocked(savedConcept)) {
    state.activeConcept = savedConcept;
  } else if (recConcept && !isConceptLocked(recConcept)) {
    state.activeConcept = recConcept;
  }

  await loadLesson(state.activeConcept);
  await fetchRamState();
  initSwapStage();
  initSocraticLab();
  applyViewModePreference();
  loadTracerPreset('rebinding', false);

  // Keyboard shortcut: Ctrl+Enter or Cmd+Enter to evaluate answer
  const lessonInput = document.getElementById('lesson-answer-input');
  if (lessonInput) {
    lessonInput.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        submitLessonAnswer();
      }
    });
  }

  // Clear tracked sample PDF binary mode if user edits textarea manually
  const ingestArea = document.getElementById('ingest-content');
  if (ingestArea) {
    ingestArea.addEventListener('input', () => {
      state.loadedSamplePdf = null;
    });
  }
}

async function fetchSystemStatus() {
  try {
    const res = await fetch('/api/status');
    const data = await res.json();
    state.activeStudent = data.active_student;
    state.frontier = data.frontier || { ready: [], in_progress: [], mastered: [], locked: [] };
    if (typeof data.mastery_threshold === 'number' && data.mastery_threshold > 0) {
      state.masteryThreshold = data.mastery_threshold;
    }
    state.auditHash = data.ledger_audit?.fingerprint || 'unavailable';
    state.evaluatorMode = data.evaluator_mode || 'rule_fallback';
    state.llmAvailable = Boolean(data.llm_available);
    state.recommendation = data.recommendation || null;
    if (data.session_cursor) {
      state.sessionCursor = data.session_cursor;
    }

    // Clean student header label (no raw internal student_id slug)
    const learnerLabel = document.getElementById('top-learner-label');
    if (learnerLabel && data.active_student) {
      learnerLabel.innerText = data.active_student.name || 'Student';
    }

    // Evaluator mode badge
    syncEvaluatorModeUI();

    // 4-Bucket Frontier Summary Counters
    const fMastered = document.getElementById('frontier-count-mastered');
    if (fMastered) fMastered.innerText = (state.frontier.mastered || []).length;
    const fProgress = document.getElementById('frontier-count-progress');
    if (fProgress) fProgress.innerText = (state.frontier.in_progress || []).length;
    const fReady = document.getElementById('frontier-count-ready');
    if (fReady) fReady.innerText = (state.frontier.ready || []).length;
    const fLocked = document.getElementById('frontier-count-locked');
    if (fLocked) fLocked.innerText = (state.frontier.locked || []).length;

    // Student-friendly Next Step Recommendation Banner
    if (state.recommendation) {
      const rec = state.recommendation;
      const friendlyLabels = {
        INTRODUCE: 'UP NEXT',
        PRACTICE: 'KEEP GOING',
        REMEDIATE: 'NEEDS REVIEW',
        COMPLETE: 'ALL COMPLETE',
      };
      const friendlyAction = friendlyLabels[rec.action_type] || 'UP NEXT';
      const actionBadge = document.getElementById('tutor-action-badge');
      if (actionBadge) {
        actionBadge.innerHTML = `<span class="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-pulse"></span><span>${escapeHtml(friendlyAction)}</span>`;
      }
      const targetTitle = document.getElementById('tutor-target-title');
      if (targetTitle) {
        targetTitle.innerText = rec.target_concept_title || rec.target_concept_id || 'Next Chapter';
      }
      const rationaleText = document.getElementById('tutor-rationale-text');
      if (rationaleText) {
        const title = rec.target_concept_title || 'this lesson';
        rationaleText.innerText = rec.action_type === 'REMEDIATE'
          ? `Let's clear up a misconception in "${title}" before moving ahead.`
          : (rec.action_type === 'PRACTICE'
              ? `Keep practicing "${title}" to reach 70% mastery and unlock the next topic.`
              : `You're ready to start "${title}"!`);
      }
      const prereqBadge = document.getElementById('tutor-prereq-badge');
      if (prereqBadge) {
        prereqBadge.innerText = rec.prerequisites_verified ? 'Unlocked' : 'Active';
      }
    }

    const fingerprintLabel = document.getElementById('sidebar-fingerprint');
    if (fingerprintLabel) fingerprintLabel.innerText = `Seal: ${String(state.auditHash).slice(0, 10)}`;

    const auditMainLabel = document.getElementById('audit-main-fingerprint');
    if (auditMainLabel) auditMainLabel.innerText = state.auditHash;

    // Cockpit pills
    const frontierTarget = (state.frontier.in_progress && state.frontier.in_progress[0]) ||
                           (state.frontier.ready && state.frontier.ready[0]) ||
                           'py.variables';
    const phasePill = document.getElementById('cockpit-phase-pill');
    if (phasePill) phasePill.innerText = 'Frontier Learning';

    const conceptPill = document.getElementById('cockpit-concept-pill');
    if (conceptPill) conceptPill.innerText = frontierTarget;

    const homeSub = document.getElementById('home-subtitle');
    if (homeSub) {
      homeSub.innerHTML = `Socratic tutor active • Target concept: <code class="text-codex-text font-mono text-xs">${frontierTarget}</code>`;
    }
  } catch (err) {
    console.error('Error fetching status:', err);
  }
}

function launchTutorRecommendation() {
  if (state.recommendation && state.recommendation.target_concept_id) {
    showConceptLesson(state.recommendation.target_concept_id);
    const qSection = document.getElementById('lesson-diagnostic-prompt');
    if (qSection) qSection.scrollIntoView({ behavior: 'smooth' });
  } else {
    showConceptLesson('py.variables');
  }
}

function syncEvaluatorModeUI() {
  const isLLM = state.evaluatorMode === 'llm_rag_grounded';
  const label = isLLM
    ? (state.llmAvailable ? 'LLM RAG Grounded' : 'LLM Mode (Rule Fallback)')
    : 'Offline Fallback';
  const evalHeader = document.getElementById('header-eval-mode-text');
  if (evalHeader) evalHeader.innerText = label;
  const evalModalBtn = document.getElementById('modal-eval-mode-btn');
  if (evalModalBtn) evalModalBtn.innerText = label;
}

async function resetStudentProgress() {
  if (!confirm("Are you sure you want to reset this learner's progress to 0% (Beginner Mode)? All chapter masteries and audit records will reset.")) {
    return;
  }
  try {
    const res = await fetch('/api/students/reset', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({})
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || 'Reset failed.');
    clearClientSnapshot(state.activeStudent?.username || state.activeStudent?.student_id);
    state.sessionCursor = { question_indexes: {}, consecutive_failures: {}, last_active_concept: null };
    hideModal('studentModal');
    await fetchSystemStatus();
    await fetchCurriculum();
    await loadLesson('py.variables');
    initSocraticLab(true);
    if (state.activeView === 'dag') renderDAGView();
    if (state.activeView === 'plan') await refreshDailyPlan();
    if (state.activeView === 'audit') await refreshAuditTrail();
    if (state.activeView === 'socratic') renderSocraticLab();
    showToast('Progress reset to 0%. Chapter 1 is ready!', 'info');
  } catch (err) {
    console.error("Error resetting student progress:", err);
    showToast("Could not reset progress: " + err.message, 'error');
  }
}

async function toggleEvaluatorMode() {
  const nextMode = state.evaluatorMode === 'rule_fallback' ? 'llm_rag_grounded' : 'rule_fallback';
  try {
    const res = await fetch('/api/evaluator/mode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: nextMode })
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || 'Could not change mode.');
    state.evaluatorMode = data.evaluator_mode || nextMode;
    state.llmAvailable = Boolean(data.llm_available);
    syncEvaluatorModeUI();
  } catch (err) {
    console.error("Error toggling evaluator mode:", err);
  }
}

async function fetchCurriculum() {
  try {
    const res = await fetch('/api/curriculum');
    const data = await res.json();
    state.curriculum = data.concepts || [];
    if (typeof data.mastery_threshold === 'number' && data.mastery_threshold > 0) {
      state.masteryThreshold = data.mastery_threshold;
    }
    if (data.frontier && typeof data.frontier === 'object') {
      state.frontier = {
        ready: Array.isArray(data.frontier.ready) ? data.frontier.ready : [],
        in_progress: Array.isArray(data.frontier.in_progress) ? data.frontier.in_progress : [],
        mastered: Array.isArray(data.frontier.mastered) ? data.frontier.mastered : [],
        locked: Array.isArray(data.frontier.locked) ? data.frontier.locked : [],
      };
    }

    // Rehydrate cold serverless instances if local snapshot has strictly newer progress
    const serverAttempts = state.curriculum.reduce((sum, c) => sum + Number(c.attempts_count || 0), 0);
    const localSnap = loadClientSnapshot(state.activeStudent?.username || state.activeStudent?.student_id);
    const localAttempts = localSnap && localSnap.mastery_map
      ? Object.values(localSnap.mastery_map).reduce((sum, e) => sum + Number(e?.attempts_count || 0), 0)
      : 0;
    if (!state._syncInFlight && localAttempts > serverAttempts && (state.activeStudent?.username || state.activeStudent?.student_id)) {
      state._syncInFlight = true;
      try {
        const syncRes = await fetch('/api/students/sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ client_snapshot: localSnap }),
        });
        const syncData = await syncRes.json();
        if (syncRes.ok && syncData.restored > 0) {
          state._syncInFlight = false;
          await fetchSystemStatus();
          return await fetchCurriculum();
        }
      } catch (e) {
        // Ignore network error during background recovery
      } finally {
        state._syncInFlight = false;
      }
    }
    saveClientSnapshot();

    // Sync frontier bucket counters whenever curriculum refreshes
    const fMastered = document.getElementById('frontier-count-mastered');
    if (fMastered) fMastered.innerText = (state.frontier.mastered || []).length;
    const fProgress = document.getElementById('frontier-count-progress');
    if (fProgress) fProgress.innerText = (state.frontier.in_progress || []).length;
    const fReady = document.getElementById('frontier-count-ready');
    if (fReady) fReady.innerText = (state.frontier.ready || []).length;
    const fLocked = document.getElementById('frontier-count-locked');
    if (fLocked) fLocked.innerText = (state.frontier.locked || []).length;

    // Populate decay concept select dropdown if empty
    const decaySelect = document.getElementById('decay-concept-select');
    if (decaySelect && decaySelect.children.length === 0) {
      decaySelect.innerHTML = state.curriculum.map(c => 
        `<option value="${c.id}">${c.id} (${c.title.split('(')[0].trim()})</option>`
      ).join('');
      loadConceptDecayCurve(state.curriculum[0]?.id || 'py.variables');
    }

    // Populate socratic concept select dropdown if empty
    const socraticSelect = document.getElementById('socratic-concept-select');
    if (socraticSelect && socraticSelect.children.length === 0) {
      socraticSelect.innerHTML = state.curriculum.map(c => 
        `<option value="${c.id}" ${c.id === state.activeConcept ? 'selected' : ''}>${c.id} (${c.title.split('(')[0].trim()})</option>`
      ).join('');
    }

    const container = document.getElementById('sidebar-concepts-list');
    if (!container) return;

    container.innerHTML = state.curriculum.map((c, idx) => {
      const isLocked = isConceptLocked(c.id);
      const isCurrent = c.id === state.activeConcept;

      let statusDot = 'bg-zinc-600';
      let statusBadge = '';
      let rowClass = 'text-codex-secondary hover:text-white hover:bg-codex-hover';

      if (c.status === 'mastered' || c.mastery >= 0.70) {
        statusDot = 'bg-emerald-400';
        statusBadge = `<span class="text-[10px] font-mono text-emerald-400">${Math.round(c.mastery * 100)}%</span>`;
      } else if (!isLocked) {
        statusDot = 'bg-cyan-400 animate-pulse';
        statusBadge = `<span class="text-[10px] font-mono text-cyan-400">${Math.round(c.mastery * 100)}%</span>`;
      } else {
        statusDot = 'bg-zinc-600';
        statusBadge = `<span class="text-[10px] font-mono text-zinc-500">Locked</span>`;
        rowClass = 'text-zinc-500 hover:text-zinc-300 hover:bg-codex-card/50';
      }

      if (isCurrent) {
        rowClass = 'bg-codex-card text-white font-medium border border-codex-border/60';
      }

      return `
        <div onclick="showConceptLesson('${c.id}')"
          class="px-2 py-1.5 rounded-md ${rowClass} cursor-pointer transition flex items-center justify-between text-xs group">
          <div class="flex items-center space-x-2 truncate pr-2">
            <span class="w-1.5 h-1.5 rounded-full ${statusDot} shrink-0"></span>
            <span class="truncate font-sans">${idx + 1}. ${c.title.split('(')[0]}</span>
          </div>
          ${statusBadge}
        </div>
      `;
    }).join('');

  } catch (err) {
    console.error('Error fetching curriculum:', err);
  }
}

function isConceptLocked(conceptId) {
  const threshold = Number(state.masteryThreshold || 0.70);
  const c = state.curriculum.find(item => item.id === conceptId);
  if (c) {
    if (c.status === 'mastered' || Number(c.mastery || 0) >= threshold) return false;
    if (!c.prerequisites || c.prerequisites.length === 0) return false;
    for (const prereqId of c.prerequisites) {
      const prereq = state.curriculum.find(item => item.id === prereqId);
      const pMastery = prereq ? Number(prereq.mastery || 0) : 0;
      const pMastered = prereq && prereq.status === 'mastered';
      if (!pMastered && pMastery < threshold) {
        return true;
      }
    }
    return false;
  }
  // Fallback when curriculum list has not loaded yet
  return Boolean(state.frontier && Array.isArray(state.frontier.locked) && state.frontier.locked.includes(conceptId));
}

// ---------------------------------------------------------------------------
// 2. VIEW NAVIGATION & ROUTER
// ---------------------------------------------------------------------------
const VIEW_TAB_ORDER = ['home', 'lessons', 'dag', 'plan', 'socratic', 'ram', 'rag', 'audit'];

function updateNavPillIndicator(viewId, immediate = false) {
  const pill = document.getElementById('nav-pill-indicator');
  const nav = document.getElementById('top-nav-tabs');
  const activeTab = document.querySelector(`.nav-tab[data-nav-view="${viewId}"]`);
  if (!pill || !activeTab) return;

  if (nav && typeof activeTab.scrollIntoView === 'function' && window.innerWidth < 768) {
    activeTab.scrollIntoView({ behavior: immediate ? 'auto' : 'smooth', inline: 'nearest', block: 'nearest' });
  }

  if (immediate) {
    const prevTransition = pill.style.transition;
    pill.style.transition = 'none';
    pill.style.transform = `translateX(${activeTab.offsetLeft}px)`;
    pill.style.width = `${activeTab.offsetWidth}px`;
    pill.style.opacity = '1';
    void pill.offsetWidth;
    pill.style.transition = prevTransition || '';
  } else {
    pill.style.transform = `translateX(${activeTab.offsetLeft}px)`;
    pill.style.width = `${activeTab.offsetWidth}px`;
    pill.style.opacity = '1';
  }
}

function showView(viewId) {
  toggleMobileChaptersDrawer(false);
  const prevViewId = state.activeView;
  state.activeView = viewId;

  const prevIdx = VIEW_TAB_ORDER.indexOf(prevViewId);
  const nextIdx = VIEW_TAB_ORDER.indexOf(viewId);
  const enterClass = (prevIdx !== -1 && nextIdx !== -1 && prevIdx !== nextIdx)
    ? (nextIdx > prevIdx ? 'view-enter-right' : 'view-enter-left')
    : 'view-enter';

  // Toggle view panels with directional focus entrance animation
  const panels = document.querySelectorAll('.view-panel');
  panels.forEach(p => {
    p.classList.add('hidden');
    p.classList.remove('view-enter', 'view-enter-right', 'view-enter-left');
  });

  const activePanel = document.getElementById(`view-${viewId}`);
  if (activePanel) {
    activePanel.classList.remove('hidden');
    // Force reflow so switching views always replays the entrance transition
    void activePanel.offsetWidth;
    activePanel.classList.add(enterClass);
  }

  // Update top nav active tab underline and sliding spring pill
  document.querySelectorAll('.nav-tab[data-nav-view]').forEach(tab => {
    if (tab.dataset.navView === viewId) {
      tab.classList.add('active');
    } else {
      tab.classList.remove('active');
    }
  });
  updateNavPillIndicator(viewId, false);

  // Update left slim icon rail active state
  const railBtns = document.querySelectorAll('aside button[id^="nav-btn-"]');
  railBtns.forEach(btn => {
    btn.classList.remove('bg-codex-card', 'text-white');
    btn.classList.add('text-codex-secondary');
  });

  const activeBtn = document.getElementById(`nav-btn-${viewId}`);
  if (activeBtn) {
    activeBtn.classList.remove('text-codex-secondary');
    activeBtn.classList.add('bg-codex-card', 'text-white');
  }

  // Refresh sub-views
  if (viewId === 'dag') renderDAGView();
  if (viewId === 'plan') refreshDailyPlan();
  if (viewId === 'audit') refreshAuditTrail();
  if (viewId === 'ram') fetchRamState();
  if (viewId === 'socratic') {
    const socraticSelect = document.getElementById('socratic-concept-select');
    if (socraticSelect && state.activeConcept) {
      socraticSelect.value = state.activeConcept;
    }
    initSocraticLab();
    renderSocraticLab();
  }
}

function showConceptLesson(conceptId) {
  toggleMobileChaptersDrawer(false);
  showView('lessons');
  loadLesson(conceptId);
}

function toggleMobileChaptersDrawer(forceOpen) {
  const sidebar = document.getElementById('curriculum-sidebar');
  const backdrop = document.getElementById('mobile-chapters-backdrop');
  if (!sidebar) return;
  const shouldOpen = typeof forceOpen === 'boolean' ? forceOpen : !sidebar.classList.contains('mobile-open');
  sidebar.classList.toggle('mobile-open', shouldOpen);
  if (backdrop) backdrop.classList.toggle('hidden', !shouldOpen);
}

// ---------------------------------------------------------------------------
// 3. LESSONS & CHAPTER LOCKING CONTROLLER
// ---------------------------------------------------------------------------
async function loadLesson(conceptId) {
  state.activeConcept = conceptId;

  // Update cockpit pill
  const conceptPill = document.getElementById('cockpit-concept-pill');
  if (conceptPill) conceptPill.innerText = conceptId;

  // Update active concept in curriculum sidebar
  fetchCurriculum();

  // Find concept metadata
  const conceptIdx = state.curriculum.findIndex(c => c.id === conceptId);
  const concept = state.curriculum[conceptIdx] || {
    id: conceptId,
    title: conceptId.replace('py.', '').replace('_', ' ').toUpperCase(),
    prerequisites: [],
    mastery: 0.0
  };

  const chapterNum = conceptIdx >= 0 ? conceptIdx + 1 : 1;
  const breadcrumbTitle = document.getElementById('lesson-breadcrumb-title');
  if (breadcrumbTitle) {
    breadcrumbTitle.innerText = `Chapter ${chapterNum}: ${concept.title.split('(')[0]}`;
  }

  const lockedScreen = document.getElementById('locked-chapter-screen');
  const unlockedContent = document.getElementById('unlocked-chapter-content');
  const statusPill = document.getElementById('lesson-status-pill');

  // =========================================================================
  // STRICT CHAPTER LOCKING ENFORCEMENT
  // If the concept is locked, DO NOT show video, theory, code, or questions.
  // =========================================================================
  const locked = isConceptLocked(conceptId);

  if (locked) {
    // Concept is locked! Display the locked screen.
    if (lockedScreen) lockedScreen.classList.remove('hidden');
    if (unlockedContent) unlockedContent.classList.add('hidden');

    if (window.videoEngine) {
      window.videoEngine.stop();
    }

    if (statusPill) {
      statusPill.className = 'font-mono text-[10px] px-2 py-0.5 rounded bg-amber-950/60 text-amber-400 border border-amber-800/40';
      statusPill.innerText = 'Locked Chapter';
    }

    // Show ALL prerequisites and highlight the actual unmet one(s)
    const threshold = Number(state.masteryThreshold || 0.70);
    const reqPct = Math.round(threshold * 100);
    const prereqIds = Array.isArray(concept.prerequisites) ? concept.prerequisites : [];
    const prereqDetails = prereqIds.map(pid => {
      const pIdx = state.curriculum.findIndex(item => item.id === pid);
      const pObj = pIdx >= 0 ? state.curriculum[pIdx] : null;
      const pTitle = pObj ? pObj.title.split('(')[0].trim() : pid;
      const pMastery = pObj ? Number(pObj.mastery || 0) : 0;
      const isMet = Boolean((pObj && pObj.status === 'mastered') || pMastery >= threshold);
      return { id: pid, chapterNum: pIdx >= 0 ? pIdx + 1 : '?', title: pTitle, mastery: pMastery, isMet };
    });
    const unmetPrereqs = prereqDetails.filter(p => !p.isMet);
    const firstUnmet = unmetPrereqs[0] || prereqDetails[0] || null;

    const lockedTitleEl = document.getElementById('locked-concept-title');
    if (lockedTitleEl) {
      lockedTitleEl.innerText = `Chapter ${chapterNum} is Locked: ${concept.title}`;
    }

    const lockedExplEl = document.getElementById('locked-prereq-explanation');
    if (lockedExplEl) {
      if (unmetPrereqs.length > 0) {
        const namesHtml = unmetPrereqs.map(p => `<strong class="text-white">Chapter ${p.chapterNum}: ${escapeHtml(p.title)}</strong>`).join(' and ');
        lockedExplEl.innerHTML = `Reach at least <strong class="text-amber-400">${reqPct}% mastery</strong> in ${namesHtml} to unlock this chapter.`;
      } else {
        lockedExplEl.innerHTML = `Reach at least <strong class="text-amber-400">${reqPct}% mastery</strong> in all prerequisites to unlock this chapter.`;
      }
    }

    const listEl = document.getElementById('locked-prereqs-list');
    if (listEl && prereqDetails.length > 0) {
      listEl.innerHTML = prereqDetails.map(p => {
        const pct = Math.round(p.mastery * 100);
        const barW = Math.min(100, Math.round((p.mastery / threshold) * 100));
        const statusColor = p.isMet ? 'text-emerald-400' : 'text-amber-400';
        const barColor = p.isMet ? 'bg-emerald-400' : 'bg-amber-400';
        const label = p.isMet ? `${pct}% (Met)` : `${pct}% / ${reqPct}% Required`;
        return `
          <div class="p-3 rounded-xl bg-codex-card border ${p.isMet ? 'border-emerald-500/30' : 'border-amber-500/30'} space-y-2 text-left">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-codex-text font-sans font-medium">Ch. ${p.chapterNum}: ${escapeHtml(p.title)}</span>
              <span class="${statusColor}">${label}</span>
            </div>
            <div class="w-full h-1.5 rounded-full bg-zinc-800 overflow-hidden">
              <div class="h-full ${barColor} rounded-full progress-fill" style="width: ${barW}%;"></div>
            </div>
          </div>
        `;
      }).join('');
    }

    const ctaBtn = document.getElementById('locked-prereq-cta');
    if (ctaBtn) {
      if (firstUnmet && !isConceptLocked(firstUnmet.id)) {
        ctaBtn.innerText = `Go to Chapter ${firstUnmet.chapterNum}: ${firstUnmet.title} \u2192`;
        ctaBtn.onclick = () => showConceptLesson(firstUnmet.id);
      } else {
        ctaBtn.innerText = 'Go to Active Chapter \u2192';
        ctaBtn.onclick = () => jumpToActiveFrontier();
      }
    }

    return;
  }

  // =========================================================================
  // UNLOCKED CHAPTER: Render Video Explainer & Socratic Question
  // =========================================================================
  if (lockedScreen) lockedScreen.classList.add('hidden');
  if (unlockedContent) unlockedContent.classList.remove('hidden');

  if (statusPill) {
    if (concept.mastery >= 0.70) {
      statusPill.className = 'font-mono text-[10px] px-2 py-0.5 rounded bg-emerald-950/60 text-emerald-400 border border-emerald-800/40';
      statusPill.innerText = `Mastered (${Math.round(concept.mastery * 100)}%)`;
    } else {
      statusPill.className = 'font-mono text-[10px] px-2 py-0.5 rounded bg-cyan-950/60 text-cyan-400 border border-cyan-800/40';
      statusPill.innerText = `Active Frontier (${Math.round(concept.mastery * 100)}%)`;
    }
  }

  try {
    const res = await fetch(`/api/lessons/${conceptId}`);
    if (!res.ok) throw new Error('Lesson not found');
    const lesson = await res.json();
    state.lessons[conceptId] = lesson;

    // 1. Load Animated Explainer Video Player
    if (window.videoEngine) {
      window.videoEngine.loadStoryboard(conceptId);
    }

    // 2. Fetch Concept Questions for Multi-Question Progression
    try {
      const qRes = await fetch(`/api/questions/${conceptId}`);
      if (qRes.ok) {
        const qData = await qRes.json();
        state.conceptQuestions = (qData && qData.questions && qData.questions.length > 0) ? qData.questions : [];
      } else {
        state.conceptQuestions = [];
      }
    } catch (qErr) {
      console.warn('Could not fetch questions, falling back to lesson prompt:', qErr);
      state.conceptQuestions = [];
    }

    // Fallback to lesson diagnostic prompt if no questions returned
    if (!state.conceptQuestions || state.conceptQuestions.length === 0) {
      state.conceptQuestions = [{
        id: `${conceptId}_q1`,
        prompt: lesson.diagnostic_prompt || `Explain how ${concept.title} operates in Python memory.`,
        hint: "Review the theory and mental metaphor above.",
        canonical_answer: lesson.code_example || "Refer to reference syntax above.",
        explanation: lesson.theory || "Review the lesson material."
      }];
    }

    const savedIdx = state.sessionCursor?.question_indexes?.[conceptId];
    const maxIdx = Math.max(0, state.conceptQuestions.length - 1);
    state.currentQuestionIdx =
      typeof savedIdx === 'number' && savedIdx >= 0 && savedIdx <= maxIdx ? savedIdx : 0;
    syncCursor(conceptId, state.currentQuestionIdx);
    displayCurrentQuestion();
    if (state.currentQuestionIdx > 0) {
      showToast(`Resumed at Question ${state.currentQuestionIdx + 1} of ${state.conceptQuestions.length}.`, 'info');
    }

    // 3. Populate Reference Details
    const theoryEl = document.getElementById('lesson-theory');
    if (theoryEl) theoryEl.innerText = lesson.theory;

    const codeEl = document.getElementById('lesson-code-block');
    if (codeEl) codeEl.innerText = lesson.code_example;

    const analogyNameEl = document.getElementById('lesson-analogy-name');
    if (analogyNameEl && lesson.analogy) analogyNameEl.innerText = lesson.analogy.name;

    const analogyTrapEl = document.getElementById('lesson-analogy-trap');
    if (analogyTrapEl && lesson.analogy) analogyTrapEl.innerText = `Mental Trap: ${lesson.analogy.trap}`;

  } catch (err) {
    console.error('Error loading lesson content:', err);
  }
}

// ---------------------------------------------------------------------------
// 4. QUESTION & CHAPTER NAVIGATION CONTROLS
// ---------------------------------------------------------------------------
function displayCurrentQuestion() {
  if (!state.conceptQuestions || state.conceptQuestions.length === 0) return;
  const total = state.conceptQuestions.length;
  if (state.currentQuestionIdx >= total) state.currentQuestionIdx = 0;
  if (state.currentQuestionIdx < 0) state.currentQuestionIdx = 0;

  const q = state.conceptQuestions[state.currentQuestionIdx];
  if (!q) return;

  // 1. Load Individual Video Explainer for THIS Specific Question!
  if (window.videoEngine) {
    window.videoEngine.loadStoryboard(state.activeConcept, q.id, false);
  }

  // Question Prompt
  const promptEl = document.getElementById('lesson-diagnostic-prompt');
  if (promptEl) {
    promptEl.innerText = q.prompt || '';
  }

  // Counter Pill
  const counterPill = document.getElementById('question-counter-pill');
  const priorFailures = Number(state.sessionCursor?.consecutive_failures?.[q.id] || 0);
  if (counterPill) {
    counterPill.innerText = priorFailures > 0
      ? `Question ${state.currentQuestionIdx + 1} of ${total} · Try #${priorFailures + 1}`
      : `Question ${state.currentQuestionIdx + 1} of ${total}`;
  }

  // Prev / Next Mini Navigation Buttons
  const prevBtn = document.getElementById('btn-prev-question');
  if (prevBtn) {
    prevBtn.disabled = state.currentQuestionIdx === 0;
    prevBtn.className = state.currentQuestionIdx === 0
      ? 'px-1.5 py-0.5 rounded bg-zinc-900 text-zinc-600 text-[10px] font-mono cursor-not-allowed'
      : 'px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white text-[10px] font-mono transition';
  }

  const nextBtn = document.getElementById('btn-next-question');
  if (nextBtn) {
    nextBtn.disabled = state.currentQuestionIdx >= total - 1;
    nextBtn.className = state.currentQuestionIdx >= total - 1
      ? 'px-1.5 py-0.5 rounded bg-zinc-900 text-zinc-600 text-[10px] font-mono cursor-not-allowed'
      : 'px-1.5 py-0.5 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-300 hover:text-white text-[10px] font-mono transition';
  }

  // Hint Box & Toggle
  const hintText = document.getElementById('question-hint-text');
  if (hintText) {
    hintText.innerText = q.hint || 'Think about how Python allocates heap memory and binds variable labels.';
  }

  const hintBox = document.getElementById('question-hint-box');
  if (hintBox) {
    if (priorFailures >= 2) {
      hintBox.classList.remove('hidden');
    } else {
      hintBox.classList.add('hidden');
    }
  }

  const hintBtn = document.getElementById('btn-show-hint');
  if (hintBtn) {
    hintBtn.innerText = priorFailures >= 2 ? 'Hide Hint' : 'Need a Hint?';
  }

  // Step-by-step Guided Builder when resuming on a question with 2+ misses
  const resumeScaffoldBox = document.getElementById('question-scaffold-resume-box');
  if (resumeScaffoldBox) {
    if (priorFailures >= 2 && Array.isArray(q.scaffold_steps) && q.scaffold_steps.length > 0) {
      resumeScaffoldBox.classList.remove('hidden');
      renderInteractiveScaffoldBuilder(q, 'question-scaffold-resume-box', 0, true);
    } else {
      resumeScaffoldBox.classList.add('hidden');
      resumeScaffoldBox.innerHTML = '';
    }
  }

  // Input Field
  const inputEl = document.getElementById('lesson-answer-input');
  if (inputEl) {
    inputEl.value = '';
    inputEl.placeholder = `[Question ${state.currentQuestionIdx + 1} of ${total}] Explain the mechanism in your own words...`;
  }

  // Reset Feedback Card
  const feedbackCard = document.getElementById('lesson-eval-feedback-card');
  if (feedbackCard) {
    feedbackCard.classList.add('hidden');
    feedbackCard.innerHTML = '';
  }

  // Reset Submit Button
  const submitBtn = document.getElementById('lesson-submit-btn');
  if (submitBtn) {
    submitBtn.innerText = 'Evaluate Answer';
    submitBtn.disabled = false;
  }
}

function toggleHint() {
  const hintBox = document.getElementById('question-hint-box');
  const hintBtn = document.getElementById('btn-show-hint');
  if (!hintBox) return;

  const isHidden = hintBox.classList.contains('hidden');
  if (isHidden) {
    hintBox.classList.remove('hidden');
    if (hintBtn) hintBtn.innerText = 'Hide Hint';
  } else {
    hintBox.classList.add('hidden');
    if (hintBtn) hintBtn.innerText = 'Need a Hint?';
  }
}

async function syncCursor(conceptId, questionIndex) {
  if (!conceptId) return;
  state.sessionCursor = state.sessionCursor || { question_indexes: {}, consecutive_failures: {}, last_active_concept: null };
  state.sessionCursor.last_active_concept = conceptId;
  state.sessionCursor.question_indexes = state.sessionCursor.question_indexes || {};
  state.sessionCursor.question_indexes[conceptId] = questionIndex;
  try {
    await fetch('/api/students/cursor', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ concept_id: conceptId, question_index: questionIndex })
    });
  } catch (e) {
    // Non-blocking background sync
  }
}

function nextQuestion() {
  const total = state.conceptQuestions ? state.conceptQuestions.length : 0;
  if (state.currentQuestionIdx + 1 < total) {
    state.currentQuestionIdx++;
    syncCursor(state.activeConcept, state.currentQuestionIdx);
    displayCurrentQuestion();
    scrollToQuestion();
  } else {
    // End of questions reached
    const c = state.curriculum.find(item => item.id === state.activeConcept);
    if (c && (c.mastery >= 0.70 || c.status === 'mastered')) {
      navNextChapter();
    } else {
      state.currentQuestionIdx = 0;
      syncCursor(state.activeConcept, 0);
      displayCurrentQuestion();
      scrollToQuestion();
    }
  }
}

function prevQuestion() {
  if (state.currentQuestionIdx > 0) {
    state.currentQuestionIdx--;
    syncCursor(state.activeConcept, state.currentQuestionIdx);
    displayCurrentQuestion();
    scrollToQuestion();
  }
}

function tryAgainCurrentQuestion() {
  const input = document.getElementById('lesson-answer-input');
  if (input) {
    input.focus();
    input.select();
  }
  scrollToQuestion();
}

function restartChapterQuestions() {
  state.currentQuestionIdx = 0;
  syncCursor(state.activeConcept, 0);
  displayCurrentQuestion();
  scrollToQuestion();
}

function reattemptCurrentQuestion() {
  const input = document.getElementById('lesson-answer-input');
  const feedbackCard = document.getElementById('lesson-eval-feedback-card');
  if (feedbackCard) {
    feedbackCard.classList.add('hidden');
    feedbackCard.innerHTML = '';
  }
  if (input) {
    input.value = '';
    input.focus();
  }
  if (window.videoEngine) {
    const q = (state.conceptQuestions && state.conceptQuestions[state.currentQuestionIdx]) || {};
    window.videoEngine.loadStoryboard(state.activeConcept, q.id, false);
  }
  showToast('Ready to reattempt this question.', 'info');
  scrollToQuestion();
}

function navPrevChapter() {
  const currentIdx = state.curriculum.findIndex(c => c.id === state.activeConcept);
  if (currentIdx > 0) {
    loadLesson(state.curriculum[currentIdx - 1].id);
  }
}

function navNextChapter() {
  const currentIdx = state.curriculum.findIndex(c => c.id === state.activeConcept);
  if (currentIdx >= 0 && currentIdx < state.curriculum.length - 1) {
    loadLesson(state.curriculum[currentIdx + 1].id);
  }
}

function jumpToActiveFrontier() {
  const target = (state.frontier.in_progress && state.frontier.in_progress[0]) ||
                 (state.frontier.ready && state.frontier.ready[0]) ||
                 'py.variables';
  showConceptLesson(target);
}

function scrollToQuestion() {
  const qSection = document.getElementById('socratic-practice-section');
  if (qSection) {
    qSection.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const input = document.getElementById('lesson-answer-input');
    if (input) input.focus();
  }
}

// ---------------------------------------------------------------------------
// 5. INTERACTIVE MEMORY EXECUTION TRACE STEPPER & FOLLOW-UP CONTROLLER
// ---------------------------------------------------------------------------
const MEMORY_STEPS_CATALOG = {
  "q_var_01": [
    {
      step: 1,
      title: "Initial State in RAM: Variable 'x' is bound to 10",
      code: "x = 10",
      desc: "Python creates an integer object 10 at address 0x7ffe10 in RAM and binds the label 'x'.",
      boxes: [
        { label: "x", addr: "0x7ffe10", val: "10", type: "int", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }
      ]
    },
    {
      step: 2,
      title: "Evaluate Right-Hand Side (x + 1) in CPU ALU",
      code: "x + 1   # Fetches 10 -> Computes 10 + 1 = 11",
      desc: "Python reads value 10 from 0x7ffe10 and computes 10 + 1 = 11 in the CPU arithmetic unit.",
      boxes: [
        { label: "x (read)", addr: "0x7ffe10", val: "10", type: "int", border: "border-zinc-600 text-zinc-400" },
        { label: "CPU ALU", addr: "register", val: "11", type: "result", border: "border-amber-400 text-amber-300 animate-pulse glow-box-amber" }
      ]
    },
    {
      step: 3,
      title: "Allocate New 28-Byte Integer Object 11 in Heap RAM",
      code: "int(11)  # Allocates new memory at 0x7ffe28",
      desc: "Python allocates a brand-new integer object with value 11 at a separate address in memory.",
      boxes: [
        { label: "Old (unreferenced)", addr: "0x7ffe10", val: "10", type: "int", border: "border-zinc-800 text-zinc-600" },
        { label: "New Object", addr: "0x7ffe28", val: "11", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    },
    {
      step: 4,
      title: "Rebind Label 'x' to the New Address 0x7ffe28",
      code: "x = 11   # Sticky label moves to 0x7ffe28",
      desc: "The yellow sticky label 'x' is moved to 0x7ffe28. The operation is sequential across time!",
      boxes: [
        { label: "x", addr: "0x7ffe28", val: "11", type: "int", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }
      ]
    }
  ],
  "q_var_02": [
    {
      step: 1,
      title: "Step 1: a = 10 (Initialize 'a')",
      code: "a = 10",
      desc: "Python binds label 'a' to integer 10 at address 0x7ffe10.",
      boxes: [
        { label: "a", addr: "0x7ffe10", val: "10", type: "int", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }
      ]
    },
    {
      step: 2,
      title: "Step 2: b = a (One-Time Snapshot Copy)",
      code: "b = a",
      desc: "Python inspects 'a' (10) and binds 'b' to the same object at that moment. Variables are NOT linked!",
      boxes: [
        { label: "a", addr: "0x7ffe10", val: "10", type: "int", border: "border-cyan-400 text-cyan-300" },
        { label: "b", addr: "0x7ffe10", val: "10", type: "int", border: "border-amber-400 text-amber-300 glow-box-amber" }
      ]
    },
    {
      step: 3,
      title: "Step 3: a = 20 (Rebind 'a' Only)",
      code: "a = 20",
      desc: "Python allocates 20 at 0x7ffe28 and rebinds 'a'. Label 'b' is completely untouched!",
      boxes: [
        { label: "a (moved)", addr: "0x7ffe28", val: "20", type: "int", border: "border-cyan-400 text-cyan-300" },
        { label: "b (still on 10)", addr: "0x7ffe10", val: "10", type: "int", border: "border-amber-400 text-amber-300 glow-box-amber" }
      ]
    },
    {
      step: 4,
      title: "Step 4: Final State — b is 10 Untouched",
      code: "print(b)  # Outputs 10",
      desc: "Because variables store independent references, changing 'a' had zero impact on 'b'.",
      boxes: [
        { label: "a", addr: "0x7ffe28", val: "20", type: "int", border: "border-zinc-500 text-zinc-300" },
        { label: "b", addr: "0x7ffe10", val: "10", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    }
  ],
  "q_var_03": [
    {
      step: 1,
      title: "Initial State: Two Full Cups (x = 10, y = 20)",
      code: "x = 10\ny = 20",
      desc: "Cup x holds Milk (10); Cup y holds Juice (20). Direct overwrite x = y would destroy Milk forever!",
      boxes: [
        { label: "x (Milk)", addr: "0x7ffe10", val: "10", type: "int", border: "border-cyan-400 text-cyan-300 glow-box-cyan" },
        { label: "y (Juice)", addr: "0x7ffe18", val: "20", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" },
        { label: "temp", addr: "Buffer", val: "Empty", type: "None", border: "border-dashed border-zinc-700 text-zinc-600" }
      ]
    },
    {
      step: 2,
      title: "Step 1: temp = x (Safe Holding Buffer)",
      code: "temp = x",
      desc: "We copy 10 into holding box 'temp'. Now Milk is safe from being overwritten!",
      boxes: [
        { label: "x", addr: "0x7ffe10", val: "10", type: "int", border: "border-cyan-400 text-cyan-300" },
        { label: "y", addr: "0x7ffe18", val: "20", type: "int", border: "border-emerald-400 text-emerald-300" },
        { label: "temp (Buffered)", addr: "0x7ffe10", val: "10", type: "int", border: "border-amber-400 text-amber-300 glow-box-amber" }
      ]
    },
    {
      step: 3,
      title: "Step 2: x = y (Safe Overwrite)",
      code: "x = y",
      desc: "Cup x is overwritten with 20. This is safe because x's original 10 is preserved inside 'temp'.",
      boxes: [
        { label: "x (Updated)", addr: "0x7ffe18", val: "20", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" },
        { label: "y", addr: "0x7ffe18", val: "20", type: "int", border: "border-emerald-400 text-emerald-300" },
        { label: "temp (Saved Milk)", addr: "0x7ffe10", val: "10", type: "int", border: "border-amber-400 text-amber-300" }
      ]
    },
    {
      step: 4,
      title: "Step 3: y = temp (Complete Swap)",
      code: "y = temp",
      desc: "We copy the saved 10 from 'temp' into y. Both values are completely swapped: x = 20, y = 10!",
      boxes: [
        { label: "x (Swapped)", addr: "0x7ffe18", val: "20", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" },
        { label: "y (Swapped)", addr: "0x7ffe10", val: "10", type: "int", border: "border-cyan-400 text-cyan-300 glow-box-cyan" },
        { label: "temp", addr: "Buffer", val: "10", type: "int", border: "border-zinc-700 text-zinc-500" }
      ]
    }
  ],
  "q_types_01": [
    {
      step: 1,
      title: "Step 1: Evaluate Quotes as Strings",
      code: 'a = "5"; b = "5"',
      desc: "Wrapping digits in quotation marks allocates <class 'str'> text objects, not <class 'int'> integers.",
      boxes: [
        { label: "Left Operand", addr: "0x7ffe30", val: '"5"', type: "str", border: "border-purple-400 text-purple-300 glow-box-cyan" },
        { label: "Right Operand", addr: "0x7ffe38", val: '"5"', type: "str", border: "border-purple-400 text-purple-300" }
      ]
    },
    {
      step: 2,
      title: "Step 2: Concatenate Two Text Tapes",
      code: '"5" + "5"  ->  "55"',
      desc: "For str + str, the '+' operator glues character sequences end-to-end instead of performing arithmetic.",
      boxes: [
        { label: "Result", addr: "0x7ffe40", val: '"55"', type: "str", border: "border-amber-400 text-amber-300 glow-box-amber" }
      ]
    }
  ],
  "q_types_02": [
    {
      step: 1,
      title: "Step 1: '18' Is Stored as Text (str)",
      code: "age = '18'",
      desc: "Adding string '18' directly to int 1 raises TypeError under Python's strong typing rules.",
      boxes: [
        { label: "age", addr: "0x7ffe50", val: "'18'", type: "str", border: "border-purple-400 text-purple-300" }
      ]
    },
    {
      step: 2,
      title: "Step 2: Explicit int() Conversion & Addition",
      code: "int(age) + 1  ->  19",
      desc: "int(age) parses the digits into integer 18 so arithmetic addition yields 19.",
      boxes: [
        { label: "int(age)", addr: "0x7ffe58", val: "18", type: "int", border: "border-cyan-400 text-cyan-300" },
        { label: "Result", addr: "0x7ffe60", val: "19", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    }
  ],
  "q_ops_01": [
    {
      step: 1,
      title: "True Division '/' Produces a Float",
      code: "7 / 2  ->  3.5",
      desc: "Single slash '/' always returns a floating-point number preserving the decimal part.",
      boxes: [
        { label: "7 / 2", addr: "float", val: "3.5", type: "float", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }
      ]
    },
    {
      step: 2,
      title: "Floor Division '//' Rounds Down to Int",
      code: "7 // 2  ->  3",
      desc: "Double slash '//' computes the floor quotient towards negative infinity.",
      boxes: [
        { label: "7 // 2", addr: "int", val: "3", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    }
  ],
  "q_cond_01": [
    {
      step: 1,
      title: "Independent 'if' Statements Test Everything",
      code: "if cond1: ...\\nif cond2: ...",
      desc: "Each separate 'if' evaluates independently; multiple bodies can execute if multiple conditions are True.",
      boxes: [
        { label: "if #1", addr: "branch", val: "Evaluated", type: "bool", border: "border-amber-400 text-amber-300" },
        { label: "if #2", addr: "branch", val: "Also Evaluated", type: "bool", border: "border-amber-400 text-amber-300" }
      ]
    },
    {
      step: 2,
      title: "'if / elif / else' Stops on First True",
      code: "if cond1: ...\\nelif cond2: ...",
      desc: "As soon as one branch matches True, Python executes it and skips all subsequent elif/else clauses.",
      boxes: [
        { label: "if #1", addr: "Matched", val: "Executed", type: "bool", border: "border-emerald-400 text-emerald-300 glow-box-emerald" },
        { label: "elif #2", addr: "Mutually Excl", val: "Skipped", type: "bool", border: "border-zinc-700 text-zinc-500" }
      ]
    }
  ],
  "q_lists_01": [
    {
      step: 1,
      title: "Zero-Based Offset Indexing",
      code: "fruits = ['apple', 'banana', 'cherry']",
      desc: "Index represents memory offset from the start of the list: index 0 has offset 0 -> 'apple'.",
      boxes: [
        { label: "fruits[0]", addr: "offset +0", val: "'apple'", type: "str", border: "border-emerald-400 text-emerald-300 glow-box-emerald" },
        { label: "fruits[1]", addr: "offset +1", val: "'banana'", type: "str", border: "border-zinc-700 text-zinc-400" },
        { label: "fruits[2]", addr: "offset +2", val: "'cherry'", type: "str", border: "border-zinc-700 text-zinc-400" }
      ]
    }
  ],
  "q_loops_01": [
    {
      step: 1,
      title: "Half-Open Interval [start, stop)",
      code: "list(range(1, 5))",
      desc: "range(1, 5) starts at 1 (inclusive) and stops before 5 (exclusive), yielding 1, 2, 3, 4.",
      boxes: [
        { label: "Index 0", addr: "start", val: "1", type: "int", border: "border-cyan-400 text-cyan-300" },
        { label: "Middle", addr: "step +1", val: "2, 3", type: "int", border: "border-cyan-400 text-cyan-300" },
        { label: "Last < 5", addr: "stop - 1", val: "4", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    }
  ],
  "q_while_01": [
    {
      step: 1,
      title: "State Mutation Drives Termination",
      code: "while count < 3:\\n    count += 1",
      desc: "If variables inside the while condition never change (or there is no break), the condition stays True forever.",
      boxes: [
        { label: "Pass 1", addr: "count=0", val: "True -> 1", type: "loop", border: "border-cyan-400 text-cyan-300" },
        { label: "Pass 3", addr: "count=3", val: "False -> Exit", type: "loop", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    }
  ],
  "q_fn_intro": [
    {
      step: 1,
      title: "Step 1: Pass Input 4 into Parameter n",
      code: "double(4)  ->  n = 4",
      desc: "Python puts the argument 4 into the function's input variable n.",
      boxes: [{ label: "Parameter n", addr: "local", val: "4", type: "int", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }]
    },
    {
      step: 2,
      title: "Step 2: Multiply & Return Answer",
      code: "return 4 * 2  ->  result = 8",
      desc: "n * 2 equals 8, and return hands 8 back to store inside result.",
      boxes: [{ label: "result", addr: "caller", val: "8", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }]
    }
  ],
  "q_fn_params": [
    {
      step: 1,
      title: "Step 1: Pass 'Sam' into Parameter name",
      code: "greet('Sam')  ->  name = 'Sam'",
      desc: "The argument 'Sam' replaces the parameter name inside the function.",
      boxes: [{ label: "Parameter name", addr: "local", val: "'Sam'", type: "str", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }]
    },
    {
      step: 2,
      title: "Step 2: Join Text & Return into msg",
      code: "return 'Hello ' + 'Sam'  ->  'Hello Sam'",
      desc: "Python glues 'Hello ' and 'Sam' and returns 'Hello Sam' to store in msg.",
      boxes: [{ label: "msg", addr: "caller", val: "'Hello Sam'", type: "str", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }]
    }
  ],
  "q_fn_01": [
    {
      step: 1,
      title: "print() Writes to Console, Returns None",
      code: "def f(): print(5)  # returns None",
      desc: "print() outputs text to stdout only. Callers cannot store or compute with printed output.",
      boxes: [
        { label: "Console", addr: "stdout", val: "5", type: "output", border: "border-amber-400 text-amber-300" },
        { label: "Caller Receives", addr: "stack", val: "None", type: "NoneType", border: "border-rose-400 text-rose-300" }
      ]
    },
    {
      step: 2,
      title: "return Hands Data Back to Caller",
      code: "def f(): return 5  # res = f() -> 5",
      desc: "The return statement exits the function call frame and passes the object reference back to the caller.",
      boxes: [
        { label: "Stack Frame", addr: "return", val: "5", type: "int", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }
      ]
    }
  ]
};

function getMemorySteps(qId) {
  if (MEMORY_STEPS_CATALOG[qId]) return MEMORY_STEPS_CATALOG[qId];
  return [
    {
      step: 1,
      title: "Step 1: Read Values from Memory",
      code: "# Fetching references from RAM",
      desc: "Python locates the variables at their 64-bit heap addresses in RAM.",
      boxes: [{ label: "Input", addr: "0x7ffe10", val: "Initial State", type: "ref", border: "border-cyan-400 text-cyan-300 glow-box-cyan" }]
    },
    {
      step: 2,
      title: "Step 2: CPU ALU Operation",
      code: "# Processing operation",
      desc: "The Python runtime evaluates the expression in CPU registers before rebinding.",
      boxes: [{ label: "ALU", addr: "CPU Reg", val: "Computed Value", type: "val", border: "border-amber-400 text-amber-300 glow-box-amber" }]
    },
    {
      step: 3,
      title: "Step 3: Object Binding in RAM",
      code: "# Binding label to result",
      desc: "The label is bound to the verified heap object address.",
      boxes: [{ label: "Result", addr: "0x7ffe28", val: "Verified State", type: "result", border: "border-emerald-400 text-emerald-300 glow-box-emerald" }]
    }
  ];
}

function renderMemoryStep(qId, stepIdx = 0) {
  const steps = getMemorySteps(qId);
  const total = steps.length;
  if (stepIdx < 0) stepIdx = 0;
  if (stepIdx >= total) stepIdx = total - 1;
  state.activeMemoryStep = stepIdx;

  const current = steps[stepIdx];
  const counterEl = document.getElementById('memory-stepper-counter');
  if (counterEl) counterEl.innerText = `Step ${stepIdx + 1} of ${total}`;

  const prevBtn = document.getElementById('btn-memory-prev');
  if (prevBtn) prevBtn.disabled = stepIdx === 0;

  const nextBtn = document.getElementById('btn-memory-next');
  if (nextBtn) nextBtn.disabled = stepIdx === total - 1;

  const display = document.getElementById('memory-stepper-display');
  if (display) {
    display.innerHTML = `
      <div class="space-y-2.5">
        <div class="flex items-center justify-between text-xs font-mono">
          <span class="text-cyan-300 font-semibold">${escapeHtml(current.title)}</span>
          <code class="px-2 py-0.5 rounded bg-black/60 text-amber-300 text-[11px] border border-zinc-800">${escapeHtml(current.code)}</code>
        </div>
        <p class="text-xs text-zinc-300 leading-relaxed font-sans">${escapeHtml(current.desc)}</p>

        <!-- RAM Compartments Grid -->
        <div class="grid grid-cols-${Math.min(current.boxes.length, 3)} gap-3 pt-2">
          ${current.boxes.map(box => `
            <div class="flex flex-col items-center p-3 rounded-xl bg-[#14161b] border ${box.border} shadow-md text-center">
              <span class="text-[10px] font-mono text-zinc-400 uppercase tracking-wider">${escapeHtml(box.label)}</span>
              <div class="text-xl font-mono text-white font-bold my-1">${escapeHtml(box.val)}</div>
              <span class="text-[9px] font-mono text-zinc-500">${escapeHtml(box.addr)}</span>
            </div>
          `).join('')}
        </div>
      </div>
    `;
  }

  const pills = document.getElementById('memory-step-pills');
  if (pills) {
    pills.innerHTML = steps.map((s, idx) => `
      <button onclick="goToMemoryStep('${escapeHtml(qId)}', ${idx})"
        class="h-1.5 rounded-full transition-all ${idx === stepIdx ? 'w-6 bg-cyan-400 shadow-sm shadow-cyan-400/50' : 'w-2 bg-zinc-700'}">
      </button>
    `).join('');
  }
}

function prevMemoryStep(qId) {
  renderMemoryStep(qId, (state.activeMemoryStep || 0) - 1);
}

function nextMemoryStep(qId) {
  renderMemoryStep(qId, (state.activeMemoryStep || 0) + 1);
}

function goToMemoryStep(qId, idx) {
  renderMemoryStep(qId, idx);
}

async function submitFollowupAnswer(qId) {
  const input = document.getElementById('followup-answer-input');
  const answer = input ? input.value.trim() : '';
  if (!answer) {
    alert('Please enter your answer to the follow-up question.');
    return;
  }
  const submitBtn = document.getElementById('btn-submit-followup');
  if (submitBtn) {
    submitBtn.innerText = 'Evaluating...';
    submitBtn.disabled = true;
  }

  try {
    const res = await fetch('/api/evaluate-followup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        concept_id: state.activeConcept,
        question_id: qId,
        student_answer: answer
      })
    });
    const result = await res.json();
    const resultCard = document.getElementById('followup-eval-result');
    if (resultCard) {
      resultCard.classList.remove('hidden');
      if (result.is_correct) {
        if (state.sessionCursor?.consecutive_failures) {
          state.sessionCursor.consecutive_failures[qId] = 0;
        }
        const totalQ = (state.conceptQuestions && state.conceptQuestions.length) || 1;
        const hasNextQ = (state.currentQuestionIdx + 1) < totalQ;
        const updatedM = Number(result.updated_mastery || 0);
        const isMasteredNow = updatedM >= 0.70 || !!result.is_frontier_advanced;
        resultCard.className = 'p-3 rounded-lg bg-emerald-950/40 border border-emerald-500/50 text-xs space-y-2 scene-enter';
        resultCard.innerHTML = `
          <div class="font-mono text-emerald-400 font-bold">
            Transfer Question Solved!
          </div>
          <p class="text-zinc-200">${escapeHtml(result.feedback)}</p>
          <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
            <span class="text-[11px] font-mono text-emerald-300">Chapter Mastery: ${Math.round(updatedM * 100)}%</span>
            ${isMasteredNow ? `
              <button type="button" onclick="navNextChapter()" class="px-3 py-1 rounded bg-emerald-400 hover:bg-emerald-300 text-black font-semibold text-xs transition cursor-pointer">
                Next Chapter &rarr;
              </button>
            ` : (hasNextQ ? `
              <button type="button" onclick="nextQuestion()" class="px-3 py-1 rounded bg-emerald-400 hover:bg-emerald-300 text-black font-semibold text-xs transition cursor-pointer">
                Next Question &rarr;
              </button>
            ` : '')}
          </div>
        `;
      } else {
        resultCard.className = 'p-3 rounded-lg bg-amber-950/40 border border-amber-500/50 text-xs space-y-1 scene-enter';
        resultCard.innerHTML = `
          <div class="font-mono text-amber-400 font-bold">
            Not quite yet
          </div>
          <p class="text-zinc-200">${escapeHtml(result.feedback)}</p>
          ${result.canonical_answer ? `
            <div class="text-[11px] font-mono text-zinc-400">
              Expected: <code class="text-amber-300">${escapeHtml(result.canonical_answer)}</code>
            </div>
          ` : ''}
        `;
      }
    }
    const prevMasteredCount = (state.frontier.mastered || []).length;
    applyImmediateEvalFrontier(result);
    await fetchSystemStatus();
    await fetchCurriculum();
    if ((state.frontier.mastered || []).length > prevMasteredCount) {
      showToast('Chapter mastered! Next chapter is now unlocked.', 'success');
    }
  } catch (err) {
    console.error('Error evaluating followup:', err);
  } finally {
    if (submitBtn) {
      submitBtn.innerText = 'Submit Follow-up Answer';
      submitBtn.disabled = false;
    }
  }
}

// ---------------------------------------------------------------------------
// 5B. INTERACTIVE STEP-BY-STEP GUIDED SCAFFOLD BUILDER
// ---------------------------------------------------------------------------
function renderInteractiveScaffoldBuilder(q, mountId, stepIdx = 0, isResumeBanner = false) {
  const mountEl = document.getElementById(mountId);
  const steps = Array.isArray(q?.scaffold_steps) ? q.scaffold_steps : [];
  if (!mountEl || steps.length === 0) return;

  const safeIdx = Math.max(0, Math.min(stepIdx, steps.length - 1));
  const step = steps[safeIdx];
  const uid = mountId.replace(/[^a-zA-Z0-9_-]/g, '_');

  const pillsHtml = steps.map((s, idx) => {
    const cls = idx < safeIdx
      ? 'bg-emerald-500/30 text-emerald-300 border-emerald-500/50'
      : idx === safeIdx
        ? 'bg-cyan-500 text-black font-bold border-cyan-400'
        : 'bg-zinc-900 text-zinc-500 border-zinc-800';
    return `<span class="px-2 py-0.5 rounded border text-[10px] font-mono ${cls}">Step ${s.step_number}</span>`;
  }).join('');

  mountEl.className = 'p-3.5 rounded-xl bg-[#11151d] border border-cyan-500/40 space-y-2.5 text-xs scene-enter';
  mountEl.innerHTML = `
    <div class="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-cyan-500/20">
      <span class="font-mono text-[11px] text-cyan-300 font-bold uppercase tracking-wider">
        ${isResumeBanner ? 'Stuck? Step-by-Step Guided Builder' : 'Step-by-Step Guided Builder (No Penalty)'}
      </span>
      <div class="flex items-center gap-1">${pillsHtml}</div>
    </div>
    <p class="text-zinc-100 leading-relaxed whitespace-pre-line font-sans">${escapeHtml(step.prompt || '')}</p>
    ${step.hint ? `
      <div id="scaffold-hint-${uid}" class="hidden p-2 rounded bg-black/50 border border-cyan-700/40 text-[11px] text-cyan-300 font-mono">
        <strong>Hint:</strong> ${escapeHtml(step.hint)}
      </div>
    ` : ''}
    <div class="flex flex-col sm:flex-row gap-2">
      <input id="scaffold-input-${uid}" type="text" placeholder="Type Step ${step.step_number} answer here..."
        onkeydown="if(event.key==='Enter'){event.preventDefault();submitScaffoldStep('${escapeHtml(q.id || '')}', ${Number(step.step_number)}, '${escapeHtml(mountId)}', ${safeIdx});}"
        class="flex-1 bg-[#18181c] border border-cyan-500/30 rounded-lg px-3 py-2 text-xs text-zinc-100 placeholder-zinc-500 focus:border-cyan-400 font-mono transition" />
      <div class="flex items-center gap-1.5">
        ${step.hint ? `
          <button type="button" onclick="document.getElementById('scaffold-hint-${uid}')?.classList.toggle('hidden')"
            class="px-2.5 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 font-mono text-[11px] transition cursor-pointer">
            Hint
          </button>
        ` : ''}
        <button type="button" id="scaffold-btn-${uid}"
          onclick="submitScaffoldStep('${escapeHtml(q.id || '')}', ${Number(step.step_number)}, '${escapeHtml(mountId)}', ${safeIdx})"
          class="px-3.5 py-2 rounded-lg bg-cyan-400 hover:bg-cyan-300 text-black font-semibold text-xs transition whitespace-nowrap cursor-pointer">
          Check Step ${step.step_number}/${steps.length}
        </button>
      </div>
    </div>
    <div id="scaffold-result-${uid}" class="hidden"></div>
  `;
}

async function submitScaffoldStep(qId, stepNumber, mountId, stepIdx) {
  const uid = mountId.replace(/[^a-zA-Z0-9_-]/g, '_');
  const input = document.getElementById(`scaffold-input-${uid}`);
  const btn = document.getElementById(`scaffold-btn-${uid}`);
  const resultBox = document.getElementById(`scaffold-result-${uid}`);
  const ans = input ? input.value.trim() : '';
  if (!ans) {
    showToast(`Enter your Step ${stepNumber} answer first.`, 'warning');
    return;
  }
  if (btn) {
    btn.disabled = true;
    btn.innerText = 'Checking...';
  }
  try {
    const res = await fetch('/api/evaluate-scaffold', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        concept_id: state.activeConcept,
        question_id: qId,
        step_number: stepNumber,
        student_answer: ans,
      })
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.message || 'Could not check scaffold step.');
    }

    const q = (state.conceptQuestions || []).find(item => item.id === qId) || (state.conceptQuestions || [])[state.currentQuestionIdx];
    const steps = Array.isArray(q?.scaffold_steps) ? q.scaffold_steps : [];

    if (!data.is_correct) {
      const hintBox = document.getElementById(`scaffold-hint-${uid}`);
      if (hintBox) hintBox.classList.remove('hidden');
      if (resultBox) {
        resultBox.className = 'p-2.5 rounded-lg bg-amber-950/40 border border-amber-500/40 text-xs text-amber-200 space-y-1';
        resultBox.innerHTML = `<div class="font-mono text-amber-300 font-semibold">${escapeHtml(data.feedback || 'Almost! Try using the hint above.')}</div>`;
      }
      if (btn) {
        btn.disabled = false;
        btn.innerText = `Check Step ${stepNumber}/${steps.length}`;
      }
      return;
    }

    if (!data.completed_all_steps && stepIdx + 1 < steps.length) {
      showToast(`Step ${stepNumber} solved! Moving to Step ${stepNumber + 1}.`, 'success');
      renderInteractiveScaffoldBuilder(q, mountId, stepIdx + 1, false);
      const nextInput = document.getElementById(`scaffold-input-${uid}`);
      if (nextInput) nextInput.focus();
      return;
    }

    // All scaffold steps completed! Award restorative progress cleanly
    if (state.sessionCursor?.consecutive_failures) {
      state.sessionCursor.consecutive_failures[qId] = 0;
    }
    const prevMasteredCount = (state.frontier.mastered || []).length;
    applyImmediateEvalFrontier(data);
    await fetchSystemStatus();
    await fetchCurriculum();

    const mountEl = document.getElementById(mountId);
    const updatedMastery = Number(data.updated_mastery || 0);
    const isMasteredNow = updatedMastery >= 0.70 || !!data.is_frontier_advanced;
    const totalQ = (state.conceptQuestions && state.conceptQuestions.length) || 1;
    const hasNextQ = (state.currentQuestionIdx + 1) < totalQ;

    if (mountEl) {
      mountEl.className = 'p-3.5 rounded-xl bg-emerald-950/40 border border-emerald-500/50 space-y-2.5 text-xs scene-enter';
      mountEl.innerHTML = `
        <div class="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-emerald-300 font-bold">
          <span>Step-by-Step Solution Built! (${steps.length}/${steps.length} Steps Complete)</span>
          <span>Chapter Mastery: ${Math.round(updatedMastery * 100)}%</span>
        </div>
        <p class="text-emerald-100 leading-relaxed">${escapeHtml(data.feedback || 'Great work building the solution step by step!')}</p>
        <div class="flex flex-wrap items-center gap-2 pt-1">
          <button type="button" onclick="reattemptCurrentQuestion()" class="px-3 py-1.5 rounded-lg bg-[#202026] hover:bg-[#2a2a32] text-zinc-200 border border-codex-border font-mono text-xs transition cursor-pointer">
            Write Full Answer Yourself
          </button>
          ${isMasteredNow ? `
            <button type="button" onclick="navNextChapter()" class="px-4 py-1.5 rounded-lg bg-emerald-400 hover:bg-emerald-300 text-black font-bold text-xs transition cursor-pointer">
              Chapter Mastered (${Math.round(updatedMastery * 100)}%) &mdash; Next Chapter &rarr;
            </button>
          ` : (hasNextQ ? `
            <button type="button" onclick="nextQuestion()" class="px-4 py-1.5 rounded-lg bg-emerald-400 hover:bg-emerald-300 text-black font-semibold text-xs transition cursor-pointer">
              Next Question &rarr;
            </button>
          ` : `
            <button type="button" onclick="restartChapterQuestions()" class="px-3.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200 border border-emerald-500/40 font-mono text-xs transition cursor-pointer">
              Practice Chapter Questions Again
            </button>
          `)}
        </div>
      `;
    }
    if ((state.frontier.mastered || []).length > prevMasteredCount) {
      showToast('Chapter mastered! Next chapter is now unlocked.', 'success');
    } else {
      showToast('All guided steps solved!', 'success');
    }
  } catch (err) {
    console.error('Error evaluating scaffold step:', err);
    if (resultBox) {
      resultBox.className = 'p-2 rounded bg-rose-950/40 border border-rose-500/40 text-xs text-rose-300';
      resultBox.innerText = err.message || 'Could not evaluate step.';
    }
    if (btn) {
      btn.disabled = false;
      btn.innerText = `Check Step ${stepNumber}`;
    }
  }
}

// ---------------------------------------------------------------------------
// 6. SOCRATIC EVALUATION SUBMISSION
// ---------------------------------------------------------------------------
function renderTelemetryAndTraceHtml(result) {
  const mb = result.mastery_breakdown;
  const tf = result.temporal_forecast;
  const trace = result.execution_trace;

  let traceHtml = '';
  if (trace) {
    const stepsHtml = (trace.steps || []).slice(0, 8).map((st, idx) => {
      const vars = (st.variables || []).map(v => `${escapeHtml(v.name)}=${escapeHtml(v.value)}`).join(', ') || 'no locals yet';
      const ln = st.lineno || st.line || st.line_no || (idx + 1);
      const codeStr = st.code_line || st.code || (st.event === 'return' ? 'end of block' : '');
      return `<div class="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-black/40 border border-codex-border text-[11px] font-mono">
        <span class="text-cyan-400">Step ${idx + 1} (L${ln}): <code class="text-codex-text">${escapeHtml(codeStr)}</code></span>
        <span class="text-emerald-300">[${vars}]</span>
      </div>`;
    }).join('');
    traceHtml = `
      <div class="p-3 rounded-lg bg-[#141418] border border-cyan-500/30 text-xs space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px]">
          <span class="text-cyan-400 font-bold uppercase tracking-wider">Live Python Tutor Trace of Your Submitted Code</span>
          <span class="${trace.ok ? 'text-emerald-400' : 'text-amber-400'}">${trace.ok ? `${(trace.steps || []).length} runtime frame(s)` : 'AST/Runtime Diagnostic'}</span>
        </div>
        ${trace.error ? `<div class="p-2 rounded bg-rose-950/30 border border-rose-500/30 font-mono text-[11px] text-rose-300">${escapeHtml(trace.error)}</div>` : ''}
        ${stepsHtml ? `<div class="space-y-1">${stepsHtml}</div>` : ''}
        ${trace.stdout ? `<div class="font-mono text-[10px] text-zinc-400">stdout: <code>${escapeHtml(trace.stdout)}</code></div>` : ''}
      </div>
    `;
  }

  let mathHtml = '';
  if (mb) {
    const decayedPct = tf && tf.decayed_7d !== undefined ? `${Math.round(tf.decayed_7d * 100)}%` : '—';
    const stabStr = tf && tf.stability_days !== undefined ? `${Number(tf.stability_days).toFixed(1)}d` : '—';
    const revStr = tf && tf.optimal_review_days !== undefined ? `${Number(tf.optimal_review_days).toFixed(1)}d` : '—';
    mathHtml = `
      <details class="p-3 rounded-lg bg-[#18181c] border border-codex-border text-xs">
        <summary class="cursor-pointer font-mono text-[10px] text-cyan-400 font-semibold flex flex-wrap items-center justify-between gap-2">
          <span>White-Box Math &amp; Temporal Retention Trace (${escapeHtml(mb.score_tier || 'Evaluated')} &middot; Zero-Log Parametric)</span>
          <span class="text-codex-muted">BKT + EMA + Decay Details</span>
        </summary>
        <div class="mt-2.5 pt-2.5 border-t border-codex-border space-y-2 text-[11px] font-mono">
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <div class="p-2 rounded bg-codex-card border border-codex-border">
              <div class="text-[9px] text-codex-muted uppercase">Prior M_prev</div>
              <div class="text-codex-text font-semibold">${Math.round((mb.prior_mastery || 0) * 100)}%</div>
            </div>
            <div class="p-2 rounded bg-codex-card border border-codex-border">
              <div class="text-[9px] text-codex-muted uppercase">BKT Next P(L)</div>
              <div class="text-codex-text font-semibold">${Math.round((mb.bkt_next || 0) * 100)}%</div>
            </div>
            <div class="p-2 rounded bg-codex-card border border-codex-border">
              <div class="text-[9px] text-codex-muted uppercase">EMA Blend</div>
              <div class="text-codex-text font-semibold">${Math.round((mb.ema_next || 0) * 100)}%</div>
            </div>
            <div class="p-2 rounded bg-codex-card border border-codex-border">
              <div class="text-[9px] text-codex-muted uppercase">New Mastery M_0</div>
              <div class="text-emerald-400 font-semibold">${Math.round((mb.final_mastery || 0) * 100)}%</div>
            </div>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-2 text-[10px] text-codex-secondary">
            <span>Formula: 0.35&middot;BKT + 0.65&middot;EMA &minus; ${Math.round((mb.misconception_penalty || 0) * 100)}% penalty &middot; Conf: ${Math.round((mb.confidence || 0) * 100)}%</span>
            <span>Ebbinghaus Decay: S=${stabStr}, Review=${revStr}, +7d M_eff=${decayedPct}</span>
          </div>
        </div>
      </details>
    `;
  }

  return traceHtml + mathHtml;
}

async function submitLessonAnswer() {
  const input = document.getElementById('lesson-answer-input');
  const answer = input ? input.value.trim() : '';
  if (!answer) {
    alert('Please enter an answer to evaluate.');
    return;
  }

  const submitBtn = document.getElementById('lesson-submit-btn');
  if (submitBtn) {
    submitBtn.innerText = 'Evaluating...';
    submitBtn.disabled = true;
  }

  try {
    const promptEl = document.getElementById('lesson-diagnostic-prompt');
    const qPrompt = promptEl ? promptEl.innerText.trim() : '';
    const q = (state.conceptQuestions && state.conceptQuestions[state.currentQuestionIdx]) || {};

    const res = await fetch('/api/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        concept_id: state.activeConcept,
        student_answer: answer,
        question_id: q.id || '',
        question_prompt: qPrompt,
      })
    });
    const result = await res.json();

    if (!res.ok || result.error) {
      const feedbackCard = document.getElementById('lesson-eval-feedback-card');
      if (feedbackCard) {
        feedbackCard.classList.remove('hidden');
        feedbackCard.className = 'p-4 rounded-xl bg-rose-950/30 border border-rose-500/40 text-xs space-y-1';
        feedbackCard.innerHTML = `
          <div class="font-mono text-[11px] text-rose-400 font-semibold">Evaluation error</div>
          <p class="text-rose-100 leading-relaxed">${escapeHtml(result.message || 'The evaluator could not process that answer. Please try again.')}</p>
        `;
      }
      return;
    }

    // Refresh state to update lock status & sidebar immediately from POST response first
    const prevMasteredCount = (state.frontier.mastered || []).length;
    const prevLockedCount = (state.frontier.locked || []).length;
    applyImmediateEvalFrontier(result);
    await fetchSystemStatus();
    await fetchCurriculum();

    const activeConceptObj = state.curriculum.find(c => c.id === state.activeConcept);
    const updatedMastery = Math.max(
      activeConceptObj ? (Number(activeConceptObj.mastery) || 0) : 0,
      Number(result.updated_mastery) || 0
    );

    if ((state.frontier.mastered || []).length > prevMasteredCount || (state.frontier.locked || []).length < prevLockedCount) {
      showToast('Chapter mastered! Next chapter is now unlocked.', 'success');
    }

    // Update lesson status pill
    const statusPill = document.getElementById('lesson-status-pill');
    if (statusPill) {
      if (updatedMastery >= 0.70) {
        statusPill.className = 'font-mono text-[10px] px-2 py-0.5 rounded bg-emerald-950/60 text-emerald-400 border border-emerald-800/40';
        statusPill.innerText = `Mastered (${Math.round(updatedMastery * 100)}%)`;
      } else {
        statusPill.className = 'font-mono text-[10px] px-2 py-0.5 rounded bg-cyan-950/60 text-cyan-400 border border-cyan-800/40';
        statusPill.innerText = `Active Frontier (${Math.round(updatedMastery * 100)}%)`;
      }
    }

    // Render evaluation feedback card
    const feedbackCard = document.getElementById('lesson-eval-feedback-card');
    if (feedbackCard) {
      feedbackCard.classList.remove('hidden');

      const totalQ = state.conceptQuestions ? state.conceptQuestions.length : 1;
      const currentQNumber = state.currentQuestionIdx + 1;
      const hasNextQ = currentQNumber < totalQ;
      const isMastered = updatedMastery >= 0.70;
      const scorePct = Math.round((Number(result.score) || 0) * 100);

      const explanationText = result.step_by_step_explanation || q.explanation || "Python completely evaluates the right-hand side first, allocates memory, and binds the variable name on the left to that address.";
      const canonicalText = result.canonical_answer || q.canonical_answer || "";
      const followup = result.followup || q.followup;

      if (result.is_correct) {
        // CORRECT ASSESSMENT: Straightforward mastery, reattempt option & progression
        feedbackCard.className = 'p-4 rounded-xl bg-emerald-950/30 border border-emerald-500/40 text-xs space-y-3.5 transition-all scene-enter';
        feedbackCard.innerHTML = `
          <!-- Header -->
          <div class="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] pb-2 border-b border-emerald-500/20">
            <span class="text-emerald-400 font-semibold flex items-center space-x-1.5">
              <span>Question ${currentQNumber} of ${totalQ} Solved</span>
              <span class="bg-emerald-500/20 text-emerald-300 px-1.5 py-0.5 rounded text-[10px]">${scorePct}%</span>
            </span>
            <span class="text-zinc-500 font-mono text-[10px]">Evaluator: ${escapeHtml(result.evaluator_mode || 'rule_fallback')}</span>
          </div>

          <!-- Direct Feedback -->
          <p class="text-emerald-100 font-medium leading-relaxed">${escapeHtml(result.feedback)}</p>

          <!-- Step-by-Step Mechanical Confirmation -->
          <div class="p-3 rounded-lg bg-[#0e1612] border border-emerald-500/30 text-xs space-y-1.5">
            <div class="font-mono text-[10px] text-emerald-400 font-bold uppercase tracking-wider">
              How Python Executes This in Memory
            </div>
            <div class="text-zinc-300 whitespace-pre-line leading-relaxed font-sans text-xs">
              ${escapeHtml(explanationText)}
            </div>
          </div>

          <!-- Canonical Solution Reference -->
          ${canonicalText ? `
            <div class="p-2.5 rounded-lg bg-[#090e0c] border border-emerald-500/20 text-xs space-y-1">
              <div class="font-mono text-[10px] text-emerald-400 font-bold uppercase">Canonical Reference:</div>
              <pre class="font-mono text-emerald-200/90 text-xs overflow-x-auto whitespace-pre-wrap">${escapeHtml(canonicalText)}</pre>
            </div>
          ` : ''}

          ${renderTelemetryAndTraceHtml(result)}

          <!-- Footer Metadata & Navigation Controls -->
          <div class="flex flex-col sm:flex-row items-center justify-between pt-2 border-t border-emerald-500/20 gap-2">
            <div class="flex flex-wrap items-center gap-3 text-[10px] font-mono text-zinc-400">
              <span>Citations: [${((result.cited_chunk_ids && result.cited_chunk_ids.length > 0) ? result.cited_chunk_ids : ['chunk.py.var.01']).map(cid => `<a href="javascript:void(0)" onclick="openCitationChunk('${escapeHtml(cid)}')" class="text-cyan-400 underline hover:text-cyan-300 font-mono">${escapeHtml(cid)}</a>`).join(', ')}]</span>
              <span class="text-emerald-400 font-bold">Chapter Mastery: ${Math.round(updatedMastery * 100)}%</span>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <button type="button" onclick="reattemptCurrentQuestion()" class="px-3 py-1.5 rounded-lg bg-[#202026] hover:bg-[#2a2a32] text-zinc-200 border border-codex-border font-mono text-xs transition cursor-pointer">
                Reattempt Question
              </button>
              ${hasNextQ ? `
                ${isMastered ? `
                  <button onclick="navNextChapter()" class="px-3.5 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/40 font-mono text-xs transition cursor-pointer">
                    Next Chapter &rarr;
                  </button>
                ` : ''}
                <button onclick="nextQuestion()" class="px-4 py-2 rounded-lg bg-emerald-400 hover:bg-emerald-300 text-black font-semibold text-xs transition flex items-center space-x-1.5 shadow-lg shadow-emerald-950 cursor-pointer">
                  <span>Next Question (${currentQNumber + 1} of ${totalQ})</span>
                  <span>&rarr;</span>
                </button>
              ` : (isMastered ? `
                <button onclick="navNextChapter()" class="px-4 py-2 rounded-lg bg-emerald-400 hover:bg-emerald-300 text-black font-bold text-xs transition flex items-center space-x-1.5 shadow-lg shadow-emerald-950 cursor-pointer">
                  <span>Chapter Mastered (${Math.round(updatedMastery * 100)}%) - Next Chapter</span>
                  <span>&rarr;</span>
                </button>
              ` : `
                <button onclick="restartChapterQuestions()" class="px-3.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 font-mono text-xs transition cursor-pointer">
                  <span>Practice Chapter Questions Again</span>
                </button>
              `)}
            </div>
          </div>
        `;
      } else {
        // WRONG OR PARTIAL ANSWER:
        const wrongCount = Number(result.wrong_attempts ?? state.sessionCursor?.consecutive_failures?.[q.id] ?? 1);
        const scaffoldSteps = (Array.isArray(result.scaffold_steps) && result.scaffold_steps.length > 0)
          ? result.scaffold_steps
          : (Array.isArray(q.scaffold_steps) ? q.scaffold_steps : []);
        const isGuidedRecovery = wrongCount >= 3;

        if (wrongCount >= 2) {
          const hBox = document.getElementById('question-hint-box');
          if (hBox) hBox.classList.remove('hidden');
          const hBtn = document.getElementById('btn-show-hint');
          if (hBtn) hBtn.innerText = 'Hide Hint';
        }

        // Hide the resume banner while active feedback card handles scaffolding cleanly
        const resumeScaffoldBox = document.getElementById('question-scaffold-resume-box');
        if (resumeScaffoldBox) resumeScaffoldBox.classList.add('hidden');

        // 1. Load dedicated Remedial Explainer Video
        if (window.videoEngine) {
          window.videoEngine.loadStoryboard(state.activeConcept, q.id, true);
          // Play automatically for immediate visual help
          window.videoEngine.play();
        }

        const attemptStatusBadge = isGuidedRecovery
          ? `Guided Walkthrough Unlocked (Try #${wrongCount})`
          : wrongCount === 2
            ? 'Step-by-Step Builder Unlocked (Try 2)'
            : 'Watch Remedial Video Above';

        const guidedRecoveryBanner = isGuidedRecovery ? `
          <div class="p-3.5 rounded-xl bg-purple-950/40 border border-purple-500/50 space-y-2.5 scene-enter">
            <div class="flex items-center justify-between font-mono text-[11px] text-purple-300 font-bold">
              <span>Guided Recovery Activated (3+ Wrong Attempts)</span>
              <span class="text-[10px] text-purple-400">Your earlier progress is protected</span>
            </div>
            <p class="text-xs text-purple-100 leading-relaxed">
              No worries — your mastery won't drop to zero! Walk through the interactive Step-by-Step Guided Builder below (with zero penalty), try the Live Tracer, or practice the worked solution.
            </p>
            <div class="flex flex-wrap gap-2 pt-1 font-mono text-[11px]">
              ${canonicalText ? `
                <button type="button" onclick="applyGuidedPracticeAnswer(this)" data-answer="${escapeHtml(canonicalText)}"
                  class="px-3 py-1.5 rounded-lg bg-purple-500 hover:bg-purple-400 text-black font-semibold transition cursor-pointer">
                  Fill Worked Example
                </button>
              ` : ''}
              <button type="button" onclick="openConceptInLiveTracer('${escapeHtml(state.activeConcept)}')"
                class="px-3 py-1.5 rounded-lg bg-[#20202a] hover:bg-[#2a2a36] text-cyan-300 border border-cyan-500/40 transition cursor-pointer">
                Step Through in Live Python Tracer
              </button>
              <button type="button" onclick="skipPastGuidedQuestion('${escapeHtml(q.id || '')}')"
                class="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-200 transition cursor-pointer">
                ${hasNextQ ? 'Move to Next Question &rarr;' : 'Review Chapter from Q1 &rarr;'}
              </button>
            </div>
          </div>
        ` : '';

        // 2. Render Rich Educational Breakdown with Follow-up Question AND Memory Stepper at the End
        feedbackCard.className = isGuidedRecovery
          ? 'p-4 rounded-xl bg-purple-950/20 border border-purple-500/40 text-xs space-y-4 transition-all scene-enter'
          : 'p-4 rounded-xl bg-amber-950/30 border border-amber-500/40 text-xs space-y-4 transition-all scene-enter';
        feedbackCard.innerHTML = `
          <!-- Header -->
          <div class="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] pb-2 border-b border-amber-500/20">
            <span class="${isGuidedRecovery ? 'text-purple-300' : 'text-amber-400'} font-semibold flex items-center space-x-1.5">
              <span>${scorePct > 0 ? `Partial Understanding (${scorePct}%)` : 'Misconception Diagnosed'}</span>
              <span class="text-zinc-400 text-[10px]">Question ${currentQNumber} of ${totalQ} &middot; Try #${wrongCount}</span>
            </span>
            <span class="text-amber-300 font-mono text-[10px] bg-amber-950/80 px-2 py-0.5 rounded border border-amber-700/50">
              ${escapeHtml(attemptStatusBadge)}
            </span>
          </div>

          ${guidedRecoveryBanner}

          ${(wrongCount >= 2 && scaffoldSteps.length > 0) ? `<div id="feedback-scaffold-builder"></div>` : ''}

          <!-- Diagnosed Misconception / Gap -->
          <div class="p-3 rounded-lg bg-[#201914] border border-amber-500/30 text-xs space-y-1">
            <div class="font-mono text-[10px] text-amber-400 font-bold uppercase tracking-wider">
              Why This Needs Correction
            </div>
            <p class="text-zinc-200 leading-relaxed">${escapeHtml(result.diagnosis || result.feedback || "Your explanation does not accurately describe the memory mechanism.")}</p>
            ${result.misconception_detected ? `
              <div class="mt-1.5 text-[11px] font-mono text-amber-300 flex items-center space-x-1">
                <span class="text-zinc-500">Misconception pattern:</span>
                <span class="px-1.5 py-0.5 rounded bg-black/40 text-amber-300 border border-amber-500/30 font-semibold">${escapeHtml(result.misconception_detected)}</span>
              </div>
            ` : ''}
          </div>

          <!-- 2. TRANSFER FOLLOW-UP QUESTION (Directly Below Video & Diagnosis) -->
          ${followup ? `
            <div id="followup-challenge-card" class="p-3.5 rounded-xl bg-[#1b1714] border border-amber-500/50 space-y-2.5 scene-enter">
              <div class="flex items-center justify-between pb-1.5 border-b border-amber-500/20">
                <span class="text-xs font-mono text-amber-400 font-bold uppercase tracking-wider">
                  Transfer Follow-up Question
                </span>
                <span class="text-[10px] font-mono text-zinc-400">Step 2: Apply what you learned</span>
              </div>
              <p class="text-xs text-amber-100 font-medium leading-relaxed font-sans">${escapeHtml(followup.prompt)}</p>
              ${followup.hint ? `
                <div class="p-2 rounded bg-black/40 border border-amber-700/40 text-[11px] text-amber-300 font-mono">
                  <strong>Hint:</strong> ${escapeHtml(followup.hint)}
                </div>
              ` : ''}
              <div class="space-y-2">
                <textarea id="followup-answer-input" rows="2" placeholder="Write your follow-up answer here to reinforce your understanding..."
                  class="w-full bg-[#121214] border border-amber-500/30 rounded-lg p-2.5 text-xs text-zinc-100 placeholder-zinc-500 focus:border-amber-400 font-sans transition"></textarea>
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <span class="text-[10px] font-mono text-zinc-500">Evaluates transfer &amp; awards mastery points</span>
                  <button onclick="submitFollowupAnswer('${escapeHtml(q.id || '')}')" id="btn-submit-followup" class="px-3.5 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-black font-semibold text-xs transition cursor-pointer">
                    Submit Follow-up Answer
                  </button>
                </div>
              </div>
              <div id="followup-eval-result" class="hidden"></div>
            </div>
          ` : ''}

          <!-- STEP-BY-STEP EXPLANATION OF WHAT PYTHON DOES IN MEMORY -->
          <div class="p-3.5 rounded-lg bg-[#141416] border border-zinc-700/60 text-xs space-y-2">
            <div class="font-mono text-[11px] text-amber-300 font-bold uppercase tracking-wider">
              What Python Does in Memory (Step-by-Step Breakdown)
            </div>
            <div class="text-zinc-300 whitespace-pre-line leading-relaxed font-sans text-xs pl-1">
              ${escapeHtml(explanationText)}
            </div>
          </div>

          <!-- Canonical Expected Solution / Code -->
          ${canonicalText ? `
            <div class="p-3 rounded-lg bg-[#0e0f12] border border-cyan-500/30 text-xs space-y-1.5">
              <div class="font-mono text-[10px] text-cyan-400 font-bold uppercase tracking-wider">
                Verified Correct Mechanism / Solution
              </div>
              <pre class="font-mono text-cyan-200/90 bg-black/60 p-2.5 rounded border border-zinc-800 text-xs overflow-x-auto whitespace-pre-wrap">${escapeHtml(canonicalText)}</pre>
            </div>
          ` : ''}

          <!-- 3. AT THE END: INTERACTIVE STEP-BY-STEP MEMORY EXECUTION TRACE -->
          <div id="memory-execution-trace-box" class="p-4 rounded-xl bg-[#0f1115] border border-cyan-500/40 space-y-3 scene-enter">
            <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-cyan-500/20 font-mono text-xs">
              <span class="text-cyan-400 font-bold uppercase tracking-wider">
                How It Works in Python Memory (Runtime Walkthrough)
              </span>
              <span class="text-zinc-400 text-[10px]" id="memory-stepper-counter">Step 1 of 4</span>
            </div>

            <div id="memory-stepper-display">
              <!-- Dynamically rendered by renderMemoryStep -->
            </div>

            <div class="flex items-center justify-between pt-2 border-t border-zinc-800 text-xs font-mono">
              <button onclick="prevMemoryStep('${escapeHtml(q.id || '')}')" id="btn-memory-prev" class="px-3 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-300 transition">&larr; Prev Step</button>
              <div class="flex items-center space-x-1.5" id="memory-step-pills"></div>
              <button onclick="nextMemoryStep('${escapeHtml(q.id || '')}')" id="btn-memory-next" class="px-3 py-1 rounded bg-zinc-800 hover:bg-zinc-700 text-zinc-300 transition">Next Step &rarr;</button>
            </div>
          </div>

          ${renderTelemetryAndTraceHtml(result)}

          <!-- Footer Metadata & Action Buttons -->
          <div class="flex flex-col sm:flex-row items-center justify-between pt-2 border-t border-amber-500/20 gap-2">
            <div class="flex flex-wrap items-center gap-3 text-[10px] font-mono text-zinc-400">
              <span>Citations: [${((result.cited_chunk_ids && result.cited_chunk_ids.length > 0) ? result.cited_chunk_ids : ['chunk.py.var.01']).map(cid => `<a href="javascript:void(0)" onclick="openCitationChunk('${escapeHtml(cid)}')" class="text-cyan-400 underline hover:text-cyan-300 font-mono">${escapeHtml(cid)}</a>`).join(', ')}]</span>
              <span class="text-amber-400">Chapter Mastery: ${Math.round(updatedMastery * 100)}%</span>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <button onclick="reattemptCurrentQuestion()" class="px-3.5 py-1.5 rounded-lg bg-[#2a2a30] hover:bg-[#34343a] text-amber-300 hover:text-white font-mono text-xs transition border border-amber-500/30 cursor-pointer">
                Reattempt Question
              </button>

              ${hasNextQ ? `
                <button onclick="nextQuestion()" class="px-4 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-black font-semibold text-xs transition flex items-center space-x-1.5 shadow-md cursor-pointer">
                  <span>Next Question (${currentQNumber + 1} of ${totalQ})</span>
                  <span>&rarr;</span>
                </button>
              ` : `
                <button onclick="restartChapterQuestions()" class="px-3.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 font-mono text-xs transition cursor-pointer">
                  <span>Retry Question Set</span>
                </button>
              `}
            </div>
          </div>
        `;

        // Initialize memory stepper & interactive scaffold builder (on 2+ misses)
        if (wrongCount >= 2 && scaffoldSteps.length > 0) {
          renderInteractiveScaffoldBuilder({ ...q, scaffold_steps: scaffoldSteps }, 'feedback-scaffold-builder', 0, false);
        }
        renderMemoryStep(q.id, 0);
      }
    }

  } catch (err) {
    console.error('Error evaluating answer:', err);
  } finally {
    if (submitBtn) {
      submitBtn.innerText = 'Evaluate Answer';
      submitBtn.disabled = false;
    }
  }
}

// ---------------------------------------------------------------------------
// 6. CURRICULUM DAG & TOPOLOGICAL FRONTIER VIEW (Milestone 4)
// ---------------------------------------------------------------------------
state.dagDecayDays = 0;

function setDagDecayDays(days) {
  state.dagDecayDays = Number(days) || 0;
  document.querySelectorAll('.dag-decay-btn').forEach(btn => {
    const isSel = Number(btn.dataset.decayBtn) === state.dagDecayDays;
    btn.className = isSel
      ? 'dag-decay-btn px-2 py-0.5 rounded-full bg-white text-black font-semibold cursor-pointer'
      : 'dag-decay-btn px-2 py-0.5 rounded-full text-codex-secondary hover:text-white cursor-pointer';
  });
  renderDAGView();
}

function renderDAGView() {
  const container = document.getElementById('dag-nodes-container');
  if (!container) return;

  const days = Number(state.dagDecayDays || 0);

  container.innerHTML = state.curriculum.map((c, idx) => {
    const isLocked = isConceptLocked(c.id);
    const td = c.temporal_decay || null;
    const rawMastery = Number(c.mastery || 0);
    let effectiveMastery = rawMastery;
    let stabilityDays = td ? Number(td.stability_days || 2.0) : 2.0;

    if (days > 0 && rawMastery > 0) {
      if (days === 7 && td && td.decayed_mastery_7d !== undefined) {
        effectiveMastery = Number(td.decayed_mastery_7d);
      } else if (days === 14 && td && td.decayed_mastery_14d !== undefined) {
        effectiveMastery = Number(td.decayed_mastery_14d);
      } else {
        effectiveMastery = rawMastery * Math.exp(-days / Math.max(0.5, stabilityDays));
      }
    }

    let border = 'border-codex-border';
    let badge = 'text-zinc-500 bg-zinc-900 border-zinc-800';
    let statusLabel = 'Locked';

    if (effectiveMastery >= 0.70 || (days === 0 && (c.status === 'mastered' || rawMastery >= 0.70))) {
      border = 'border-emerald-500/40 bg-emerald-950/10';
      badge = 'text-emerald-400 bg-emerald-950/40 border-emerald-800/40';
      statusLabel = 'Mastered';
    } else if (!isLocked) {
      if (rawMastery > 0) {
        const decayedBelow = days > 0 && rawMastery >= 0.70 && effectiveMastery < 0.70;
        border = decayedBelow ? 'border-rose-500/50 bg-rose-950/10' : 'border-cyan-500/50 bg-cyan-950/10';
        badge = decayedBelow
          ? 'text-rose-400 bg-rose-950/40 border-rose-800/40 animate-pulse'
          : 'text-cyan-400 bg-cyan-950/40 border-cyan-800/40 animate-pulse';
        statusLabel = decayedBelow ? 'Review Due' : 'In Progress';
      } else {
        border = 'border-amber-500/50 bg-amber-950/10';
        badge = 'text-amber-400 bg-amber-950/40 border-amber-800/40 animate-pulse';
        statusLabel = 'Ready to Learn';
      }
    }

    const rawPct = Math.round(rawMastery * 100);
    const effPct = Math.round(effectiveMastery * 100);
    const prereqList = (c.prerequisites && c.prerequisites.length > 0)
      ? c.prerequisites.map(p => `<code class="text-zinc-400 text-[10px]">${p}</code>`).join(', ')
      : '<span class="text-zinc-600 text-[10px]">None (Root)</span>';

    return `
      <div class="p-3.5 rounded-xl bg-codex-card border ${border} card-lift flex flex-col justify-between space-y-3">
        <div>
          <div class="flex items-center justify-between text-[11px] font-mono mb-1">
            <span class="text-codex-muted">Chapter ${idx + 1}</span>
            <span class="px-2 py-0.5 rounded text-[10px] border ${badge}">${statusLabel}</span>
          </div>
          <h3 class="text-xs font-semibold text-white truncate">${c.title.split('(')[0]}</h3>
          <p class="text-[11px] text-codex-secondary mt-1.5 line-clamp-2">${c.description || ''}</p>
        </div>

        <div class="space-y-2 pt-2 border-t border-codex-border text-[11px]">
          <div class="flex justify-between text-codex-muted font-mono text-[10px]">
            <span>${rawMastery > 0 ? `Stability: ${stabilityDays.toFixed(1)}d` : `Requires: ${c.prerequisites ? c.prerequisites.length : 0}`}</span>
            <span>${days > 0 && rawMastery > 0 ? `M_0 ${rawPct}% -> M_eff ${effPct}%` : `Mastery: ${rawPct}%`}</span>
          </div>
          <div class="w-full h-1.5 bg-zinc-800 rounded-full overflow-hidden relative">
            ${days > 0 && rawPct > effPct ? `<div class="absolute inset-y-0 left-0 bg-white/20" style="width: ${rawPct}%;"></div>` : ''}
            <div class="h-full bg-cyan-400 progress-fill relative z-10" style="width: ${effPct}%;"></div>
          </div>
          <div class="text-[10px] text-codex-muted">
            <span>Prereqs: </span>${prereqList}
          </div>
          <button onclick="showConceptLesson('${c.id}')"
            class="w-full py-1.5 rounded bg-[#2a2a30] hover:bg-[#34343a] text-xs font-mono text-codex-text hover:text-white transition cursor-pointer">
            ${isLocked ? 'View Requirement' : 'Open Chapter &rarr;'}
          </button>
        </div>
      </div>
    `;
  }).join('');
}

// ---------------------------------------------------------------------------
// 7. DAILY 30/60/10 SESSION PLANNER (Milestone 4)
// ---------------------------------------------------------------------------
async function refreshDailyPlan() {
  const container = document.getElementById('plan-items-container');
  if (!container) return;
  container.innerHTML = '<div class="p-3 text-xs text-codex-muted font-mono">Generating daily schedule...</div>';

  try {
    const res = await fetch('/api/session-plan?n=10');
    const data = await res.json();

    const revEl = document.getElementById('plan-review-count');
    if (revEl) revEl.innerText = `${data.counts?.review ?? 0} Items`;

    const frontEl = document.getElementById('plan-frontier-count');
    if (frontEl) frontEl.innerText = `${data.counts?.frontier ?? 0} Items`;

    const synthEl = document.getElementById('plan-synthesis-count');
    if (synthEl) synthEl.innerText = `${data.counts?.synthesis ?? 0} Item`;

    container.innerHTML = (data.items || []).map((item, idx) => {
      const bucket = String(item.bucket || item.category || '').toLowerCase();
      const conceptTitle = item.concept_title || item.concept_id || 'Concept';
      const prompt = item.exercise_prompt || item.prompt || '';
      let tagColor = 'text-codex-muted';
      if (bucket === 'review') tagColor = 'text-emerald-400';
      if (bucket === 'frontier') tagColor = 'text-amber-400';
      if (bucket === 'synthesis') tagColor = 'text-cyan-400';

      const launchControl = item.concept_id === 'synthesis'
        ? `<button onclick="document.getElementById('synthesis-challenges-container')?.scrollIntoView({behavior:'smooth', block:'start'})"
            class="px-2.5 py-1 rounded bg-[#2a2a30] hover:bg-[#34343a] text-xs font-mono text-cyan-300 hover:text-white shrink-0 transition cursor-pointer">Solve Challenge ➔</button>`
        : `<button onclick="showConceptLesson('${item.concept_id}')"
            class="px-2.5 py-1 rounded bg-[#2a2a30] hover:bg-[#34343a] text-xs font-mono text-codex-secondary hover:text-white shrink-0 transition cursor-pointer">Launch</button>`;

      return `
        <div class="p-3 rounded-xl bg-codex-card border border-codex-border hover:bg-codex-hover transition flex items-center justify-between space-x-4">
          <div class="space-y-0.5 max-w-xl">
            <div class="flex items-center space-x-2 text-[11px] font-mono">
              <span class="text-codex-muted">#${idx + 1}</span>
              <span class="${tagColor} uppercase font-medium">${escapeHtml(bucket)}</span>
              <span class="text-codex-secondary">${escapeHtml(conceptTitle)}</span>
            </div>
            <p class="text-xs text-codex-text line-clamp-1">${escapeHtml(prompt)}</p>
          </div>
          ${launchControl}
        </div>
      `;
    }).join('');

    // Fetch synthesis challenges and decay curve
    await loadSynthesisChallenges();
    await loadConceptDecayCurve(state.activeConcept || 'py.variables');

  } catch (err) {
    console.error('Error fetching plan:', err);
    container.innerHTML = '<div class="text-rose-400 text-xs">Error generating daily plan.</div>';
  }
}

async function loadSynthesisChallenges() {
  const container = document.getElementById('synthesis-challenges-container');
  if (!container) return;

  try {
    const res = await fetch('/api/synthesis-challenges');
    const data = await res.json();
    const challenges = data.challenges || [];

    container.innerHTML = challenges.map(ch => `
      <div class="p-4 rounded-xl bg-codex-card border border-codex-border space-y-3">
        <div class="flex items-center justify-between text-[11px] font-mono">
          <span class="text-cyan-400 font-bold">${escapeHtml(ch.title)}</span>
          <span class="text-codex-muted text-[10px]">${escapeHtml((ch.required_concept_ids || []).join(' + '))}</span>
        </div>
        <p class="text-xs text-codex-secondary leading-relaxed whitespace-pre-wrap">${escapeHtml(ch.prompt || '')}</p>
        ${ch.hint ? `<p class="text-[11px] text-codex-muted leading-relaxed"><span class="text-cyan-400 font-mono">Hint:</span> ${escapeHtml(ch.hint)}</p>` : ''}
        
        <div class="space-y-2 pt-2 border-t border-codex-border">
          <textarea id="synth-code-${ch.id}" rows="3" placeholder="# Write Python solution combining ${escapeHtml((ch.required_concept_ids || []).join(', '))}..."
            class="w-full bg-[#141416] border border-zinc-700 rounded-lg p-2.5 text-xs text-white font-mono placeholder-zinc-600 focus:border-cyan-400"></textarea>
          <div class="flex items-center justify-between">
            <span class="text-[10px] font-mono text-zinc-500">Compounds mastery across all ${ch.required_concept_ids ? ch.required_concept_ids.length : 0} concepts</span>
            <button onclick="submitSynthesisSolution('${ch.id}')" id="synth-btn-${ch.id}" class="px-3.5 py-1.5 rounded-lg bg-cyan-400 hover:bg-cyan-300 text-black font-semibold text-xs font-mono transition cursor-pointer">
              Submit Synthesis Solution ➔
            </button>
          </div>
          <div id="synth-result-${ch.id}" class="hidden"></div>
        </div>
      </div>
    `).join('');
  } catch (err) {
    console.error('Error loading synthesis challenges:', err);
  }
}

async function submitSynthesisSolution(challengeId) {
  const input = document.getElementById(`synth-code-${challengeId}`);
  const code = input ? input.value.trim() : '';
  const btn = document.getElementById(`synth-btn-${challengeId}`);
  const resultBox = document.getElementById(`synth-result-${challengeId}`);

  if (!code) {
    alert("Please enter Python solution code for the synthesis challenge.");
    return;
  }
  if (btn) { btn.disabled = true; btn.innerText = "Evaluating..."; }

  try {
    const res = await fetch('/api/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        concept_id: "synthesis",
        challenge_id: challengeId,
        student_answer: code
      })
    });
    const data = await res.json();
    if (resultBox) {
      resultBox.classList.remove('hidden');
      if (data.is_correct) {
        resultBox.className = "p-3 rounded-lg bg-emerald-950/40 border border-emerald-500/50 text-xs font-mono space-y-1.5 text-emerald-300";
        const updatedList = data.updated_concepts || data.required_concept_ids || [];
        resultBox.innerHTML = `
          <div class="font-bold text-emerald-400">
            Capstone Synthesis Solved - Compound Mastery Applied
          </div>
          <p class="text-zinc-200 font-sans text-xs">${escapeHtml(data.feedback)}</p>
          <div class="text-[10px] text-emerald-400">Updated Concepts: ${escapeHtml(updatedList.join(', '))}</div>
        `;
      } else {
        resultBox.className = "p-3 rounded-lg bg-amber-950/40 border border-amber-500/50 text-xs font-mono space-y-1.5 text-amber-300";
        resultBox.innerHTML = `
          <div class="font-bold text-amber-400">
            Synthesis Incomplete
          </div>
          <p class="text-zinc-200 font-sans text-xs">${escapeHtml(data.feedback)}</p>
        `;
      }
    }
    await fetchSystemStatus();
    await fetchCurriculum();
  } catch (err) {
    if (resultBox) {
      resultBox.classList.remove('hidden');
      resultBox.className = "p-3 rounded-lg bg-rose-950/40 border border-rose-500/50 text-xs font-mono text-rose-300";
      resultBox.innerText = "Error evaluating synthesis challenge: " + err.message;
    }
  } finally {
    if (btn) { btn.disabled = false; btn.innerText = "Submit Synthesis Solution ➔"; }
  }
}

async function loadConceptDecayCurve(conceptId) {
  if (!conceptId) conceptId = state.activeConcept || 'py.variables';
  const labelEl = document.getElementById('decay-stability-label');
  const tableContainer = document.getElementById('decay-projection-table-container');
  if (!tableContainer) return;
  tableContainer.innerHTML = '<div class="text-zinc-500 text-xs py-2">Computing retention projection...</div>';

  try {
    const res = await fetch(`/api/spaced-repetition/decay?concept_id=${encodeURIComponent(conceptId)}`);
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || "Could not calculate decay.");

    const stab = Number(data.stability_days) || 2.0;
    const elapsed = Number(data.days_since_practice ?? data.days_elapsed ?? 0.0);
    const retPct = Math.round((Number(data.effective_retention ?? 0.0)) * 100);
    const masteryPct = Math.round((Number(data.mastery ?? 0.0)) * 100);
    const diff = data.difficulty !== undefined ? ` | Diff: ${Number(data.difficulty).toFixed(2)}` : '';
    const optDays = data.optimal_review_days !== undefined ? ` | Next Ideal Review: ${Number(data.optimal_review_days).toFixed(1)}d` : '';

    if (labelEl) {
      labelEl.innerText = `Stability: S = ${stab.toFixed(1)}d${diff} | Mastery: ${masteryPct}% | Retention: ${retPct}%${optDays}`;
    }

    const proj = data.projections || data.retention_projection || [];
    tableContainer.innerHTML = `
      <table class="w-full text-left border-collapse">
        <thead>
          <tr class="border-b border-zinc-800 text-zinc-400 text-[10px]">
            <th class="py-1 px-2">Timeline</th>
            <th class="py-1 px-2">Projected Retention R(t)</th>
            <th class="py-1 px-2">Forgetting Factor e^(-t/S)</th>
            <th class="py-1 px-2">Cognitive Status</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-zinc-800/60 text-[11px]">
          ${proj.map(p => {
            const pct = Math.round(p.retention * 100);
            let badge = 'text-emerald-400 bg-emerald-950/30';
            if (pct < 70) badge = 'text-amber-400 bg-amber-950/30';
            if (pct < 50) badge = 'text-rose-400 bg-rose-950/30';
            return `
              <tr>
                <td class="py-1.5 px-2 text-zinc-300 font-mono">Day ${p.day}</td>
                <td class="py-1.5 px-2 font-mono">
                  <div class="flex items-center space-x-2">
                    <div class="w-16 h-1.5 bg-zinc-800 rounded-full overflow-hidden">
                      <div class="h-full ${pct >= 70 ? 'bg-emerald-400' : 'bg-amber-400'}" style="width: ${pct}%"></div>
                    </div>
                    <span class="${pct >= 70 ? 'text-emerald-400' : 'text-amber-400'} font-bold">${pct}%</span>
                  </div>
                </td>
                <td class="py-1.5 px-2 text-zinc-400 font-mono">${(Math.exp(-p.day / Math.max(0.1, stab))).toFixed(3)}</td>
                <td class="py-1.5 px-2"><span class="px-1.5 py-0.5 rounded text-[10px] border border-zinc-800 ${badge}">${escapeHtml(p.status)}</span></td>
              </tr>
            `;
          }).join('')}
        </tbody>
      </table>
    `;
  } catch (err) {
    tableContainer.innerHTML = `<div class="text-rose-400 text-xs py-2">${escapeHtml(err.message)}</div>`;
  }
}

// ---------------------------------------------------------------------------
// 8. HARDWARE RAM VISUALIZER & LOGIC VERIFIER (Milestone 1 & 2)
// ---------------------------------------------------------------------------
let swapPlayTimer = null;

async function fetchRamState() {
  try {
    const res = await fetch('/api/memory-state');
    const data = await res.json();

    const container = document.getElementById('ram-boxes-container');
    if (!container) return;

    container.innerHTML = (data.variables || []).map(v => `
      <div class="p-3.5 rounded-xl bg-codex-card border border-codex-border space-y-1.5">
        <div class="flex items-center justify-between text-[11px] font-mono text-codex-muted">
          <span>${v.label}</span>
          <span class="text-cyan-300 font-mono">${v.address}</span>
        </div>
        <div class="text-xl font-mono text-codex-text">${v.value}</div>
        <div class="flex items-center justify-between text-[10px] font-mono text-codex-muted pt-1 border-t border-codex-border">
          <span>&lt;class '${v.type}'&gt;</span>
          <span>${v.bytes} B</span>
        </div>
      </div>
    `).join('');

  } catch (err) {
    console.error('Error fetching RAM state:', err);
  }
}

function initSwapStage() {
  setSwapStep(0);
}

function setSwapStep(step) {
  const prevStep = state.swapStep;
  state.swapStep = step;
  const viewport = document.getElementById('swap-stage-viewport');
  const expl = document.getElementById('swap-explanation-text');
  if (!viewport || !expl) return;

  [0, 1, 2, 3].forEach(s => {
    const btn = document.getElementById(`swap-btn-${s}`);
    if (btn) {
      if (s === step) {
        btn.className = 'px-2.5 py-1 rounded bg-white text-black font-mono text-[11px] font-medium';
      } else {
        btn.className = 'px-2.5 py-1 rounded bg-[#2a2a30] text-codex-secondary hover:text-white font-mono text-[11px]';
      }
    }
  });

  let a_val = 10, b_val = 20, temp_val = '-';
  let arrowSvg = `<path d="M40 28 H140" stroke="rgba(233,200,182,0.2)" stroke-width="1.5" stroke-dasharray="4 4" fill="none"/>`;
  if (step === 0) {
    a_val = 10;
    b_val = 20;
    temp_val = 'Unallocated';
    expl.innerText = "Step 0 (Initial): 'a' points to 10 at 0x7ffe10; 'b' points to 20 at 0x7ffe18. Direct 'a = b' would destroy 10!";
  } else if (step === 1) {
    temp_val = 10;
    expl.innerText = "Step 1: temp = a  (Copy 64-bit reference of 'a' to holding box 'temp')";
    arrowSvg = `<path class="mem-arrow-draw" d="M56 30 Q 170 4 282 28" stroke="#e59876" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M276 23 L284 29 L275 33" stroke="#e59876" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;
  } else if (step === 2) {
    a_val = 20;
    temp_val = 10;
    expl.innerText = "Step 2: a = b     (Rebind label 'a' to point to heap object of 'b' at 0x7ffe18)";
    arrowSvg = `<path class="mem-arrow-draw" d="M170 30 Q 114 6 58 28" stroke="#f2c078" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M64 23 L56 29 L65 33" stroke="#f2c078" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;
  } else if (step === 3) {
    a_val = 20;
    b_val = 10;
    temp_val = 10;
    expl.innerText = "Step 3: b = temp  (Rebind 'b' to saved 'temp' -> Swap completed safely without data loss)";
    arrowSvg = `<path class="mem-arrow-draw" d="M282 30 Q 226 6 172 28" stroke="#7ccfa4" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M178 23 L170 29 L179 33" stroke="#7ccfa4" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;
  }

  const changed = prevStep !== undefined && prevStep !== step;
  const aAnim = changed && step === 2 ? 'mem-cell-pulse' : '';
  const bAnim = changed && step === 3 ? 'mem-cell-pulse' : '';
  const tAnim = changed && step === 1 ? 'mem-cell-pulse' : '';
  const aValAnim = changed && step === 2 ? 'mem-val-roll' : '';
  const bValAnim = changed && step === 3 ? 'mem-val-roll' : '';
  const tValAnim = changed && step === 1 ? 'mem-val-roll' : '';

  viewport.innerHTML = `
    <div class="w-full max-w-sm flex flex-col items-center">
      <svg class="w-full h-9 mb-1 overflow-visible" viewBox="0 0 338 36" aria-hidden="true">${arrowSvg}</svg>
      <div class="grid grid-cols-3 gap-6 w-full">
        <div id="swap-box-a" class="flex flex-col items-center p-3 rounded-lg bg-[#18181c] border ${step === 2 ? 'border-amber-400/80 shadow-lg shadow-amber-950/30' : 'border-codex-border'} ${aAnim}">
          <span class="text-[10px] font-mono text-codex-muted">a (0x7ffe10)</span>
          <div class="text-2xl font-mono text-codex-text mt-1 ${aValAnim}">${a_val}</div>
          <span class="text-[10px] text-zinc-500 font-mono mt-1">28 B</span>
        </div>
        <div id="swap-box-b" class="flex flex-col items-center p-3 rounded-lg bg-[#18181c] border ${step === 3 ? 'border-emerald-400/80 shadow-lg shadow-emerald-950/30' : 'border-codex-border'} ${bAnim}">
          <span class="text-[10px] font-mono text-codex-muted">b (0x7ffe18)</span>
          <div class="text-2xl font-mono text-codex-text mt-1 ${bValAnim}">${b_val}</div>
          <span class="text-[10px] text-zinc-500 font-mono mt-1">28 B</span>
        </div>
        <div id="swap-box-temp" class="flex flex-col items-center p-3 rounded-lg bg-[#18181c] border ${step === 1 ? 'border-cyan-400/80 shadow-lg shadow-cyan-950/30' : (step === 0 ? 'border-dashed border-zinc-800' : 'border-dashed border-zinc-700')} ${tAnim}">
          <span class="text-[10px] font-mono text-codex-muted">temp (0x7ffe20)</span>
          <div class="text-2xl font-mono ${temp_val === 'Unallocated' ? 'text-zinc-600 text-sm' : 'text-cyan-300'} mt-1 ${tValAnim}">${temp_val}</div>
          <span class="text-[10px] text-zinc-500 font-mono mt-1">Buffer</span>
        </div>
      </div>
    </div>
  `;
}

function prevSwapStep() {
  const prev = Math.max(0, (state.swapStep || 1) - 1);
  setSwapStep(prev);
}

function nextSwapStep() {
  const next = Math.min(3, (state.swapStep || 0) + 1);
  setSwapStep(next);
}

function togglePlaySwapMovie() {
  const btn = document.getElementById('btn-play-swap');
  if (swapPlayTimer) {
    clearInterval(swapPlayTimer);
    swapPlayTimer = null;
    if (btn) btn.innerText = "▶ Play";
  } else {
    if (btn) btn.innerText = "❚❚ Pause";
    swapPlayTimer = setInterval(() => {
      let next = (state.swapStep + 1);
      if (next > 3) next = 0;
      setSwapStep(next);
    }, 1800);
  }
}

function loadLogicPreset(preset) {
  const input = document.getElementById('logic-code-input');
  if (!input) return;
  if (preset === 'swap_3step') {
    input.value = "temp = x\nx = y\ny = temp";
  } else if (preset === 'tuple_unpack') {
    input.value = "x, y = y, x";
  } else if (preset === 'flawed_overwrite') {
    input.value = "x = y\ny = x";
  }
}

async function runASTLogicVerifier() {
  const input = document.getElementById('logic-code-input');
  const code = input ? input.value.trim() : '';
  const resultBox = document.getElementById('logic-verifier-result');
  if (!code) {
    alert("Please enter Python swap code to verify.");
    return;
  }
  if (resultBox) {
    resultBox.className = "p-3 rounded-lg text-xs font-mono bg-zinc-900 border border-zinc-700 text-zinc-300 block";
    resultBox.innerText = "Parsing AST and executing in isolated sandboxed namespace...";
  }
  try {
    const res = await fetch('/api/verify-logic', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        code: code,
        initial_state: { x: 10, y: 20 }
      })
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.message || "Logic verification failed.");
    }
    if (resultBox) {
      resultBox.classList.remove('hidden');
      if (data.verified && !data.has_data_loss) {
        resultBox.className = "p-3.5 rounded-xl text-xs font-mono bg-emerald-950/40 border border-emerald-500/50 text-emerald-300 space-y-2";
        resultBox.innerHTML = `
          <div class="flex items-center justify-between pb-1.5 border-b border-emerald-500/30">
            <span class="font-bold">AST Logic Verification Passed</span>
            <span class="text-[10px] text-emerald-400">Nodes: ${data.ast_nodes} | Safety Invariant: PRESERVED</span>
          </div>
          <p class="text-zinc-200 text-xs">${escapeHtml(data.message)}</p>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] pt-1">
            <div class="p-2 bg-black/40 rounded border border-emerald-500/20">
              <span class="text-zinc-400">Initial State:</span> <code class="text-white">${JSON.stringify(data.initial_state)}</code>
            </div>
            <div class="p-2 bg-black/40 rounded border border-emerald-500/20">
              <span class="text-zinc-400">Final State:</span> <code class="text-emerald-300">${JSON.stringify(data.final_state)}</code>
            </div>
          </div>
        `;
      } else {
        resultBox.className = "p-3.5 rounded-xl text-xs font-mono bg-amber-950/40 border border-amber-500/50 text-amber-300 space-y-2";
        resultBox.innerHTML = `
          <div class="flex items-center justify-between pb-1.5 border-b border-amber-500/30">
            <span class="font-bold">Data Loss / Logic Flaw Detected</span>
            <span class="text-[10px] text-amber-400">Nodes: ${data.ast_nodes} | Invariant: BROKEN</span>
          </div>
          <p class="text-zinc-200 text-xs">${escapeHtml(data.message)}</p>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px] pt-1">
            <div class="p-2 bg-black/40 rounded border border-amber-500/20">
              <span class="text-zinc-400">Initial State:</span> <code class="text-white">${JSON.stringify(data.initial_state)}</code>
            </div>
            <div class="p-2 bg-black/40 rounded border border-amber-500/20">
              <span class="text-zinc-400">Final State:</span> <code class="text-rose-400">${JSON.stringify(data.final_state)}</code>
            </div>
          </div>
        `;
      }
    }
  } catch (err) {
    if (resultBox) {
      resultBox.className = "p-3 rounded-lg text-xs font-mono bg-rose-950/40 border border-rose-500/40 text-rose-300";
      resultBox.innerText = "Error: " + err.message;
    }
  }
}

// ---------------------------------------------------------------------------
// 9. DYNAMIC RAG RETRIEVAL & INGESTION (Milestone 3)
// ---------------------------------------------------------------------------
async function executeRAGSearch() {
  const input = document.getElementById('rag-search-input');
  const q = input ? input.value.trim() : '';
  if (!q) return;

  const container = document.getElementById('rag-results-container');
  if (!container) return;
  container.innerHTML = '<div class="text-xs text-codex-muted font-mono">Retrieving matching chunks with pgvector cosine similarity...</div>';

  try {
    const res = await fetch(`/api/rag/search?q=${encodeURIComponent(q)}`);
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.message || 'Vector search failed.');
    }

    const results = Array.isArray(data.results) ? data.results : [];
    container.innerHTML = `
      <div class="flex items-center justify-between text-[10px] font-mono text-codex-muted pb-1 border-b border-codex-border">
        <span>Found ${results.length} hybrid citations (Dense + BM25 + RRF)</span>
        <span>Retrieval Latency: ${Number(data.latency_ms) || 0} ms</span>
      </div>
      ${results.length === 0 ? '<div class="p-3 text-xs text-codex-muted">No matching chunks found. Try a broader query.</div>' : ''}
      ${results.map(r => `
        <div class="p-3 rounded-lg bg-codex-card border border-codex-border space-y-1 card-lift">
          <div class="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono text-codex-muted">
            <span class="text-cyan-400 font-medium cursor-pointer hover:underline" onclick="openCitationChunk('${escapeHtml(r.chunk_id)}')">${escapeHtml(r.chunk_id || 'unknown')}</span>
            <span>Match: ${(Number(r.similarity) || 0).toFixed(3)} · BM25: ${(Number(r.bm25_score) || 0).toFixed(2)} · Dense: ${(Number(r.dense_score) || 0).toFixed(2)}</span>
          </div>
          <div class="text-xs font-medium text-codex-text">${escapeHtml(r.source_title || 'Untitled source')}</div>
          <p class="text-[11px] text-codex-secondary leading-relaxed">${escapeHtml(r.content || '')}</p>
        </div>
      `).join('')}
    `;
  } catch (err) {
    console.error('Error executing search:', err);
    container.innerHTML = `<div class="text-rose-400 text-xs">${escapeHtml(err.message || 'Error performing vector search.')}</div>`;
  }
}

async function loadSampleDoc(filename) {
  try {
    const res = await fetch(`/api/rag/sample-docs?doc=${encodeURIComponent(filename)}`);
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || "Failed to load sample document.");

    const fileInput = document.getElementById('ingest-filename');
    const contentInput = document.getElementById('ingest-content');
    if (fileInput) fileInput.value = data.filename || filename;
    if (contentInput) contentInput.value = data.content || '';
    state.loadedSamplePdf = data.is_pdf ? (data.filename || filename) : null;

    const statusBox = document.getElementById('ingest-status-box');
    if (statusBox) {
      statusBox.className = "p-2.5 rounded-lg text-xs font-mono bg-cyan-950/30 border border-cyan-500/30 text-cyan-300 block";
      const kindLabel = data.is_pdf ? 'PDF extracted preview' : 'Markdown document';
      statusBox.innerText = `Loaded ${kindLabel} '${data.filename}' (${data.size_bytes} bytes). Click 'Chunk, Link to DAG & Index' to ingest.`;
    }
  } catch (err) {
    alert("Could not load sample doc: " + err.message);
  }
}

async function showPGVectorSchemaModal() {
  try {
    const res = await fetch('/api/rag/schema');
    const data = await res.json();
    const ddlCode = document.getElementById('pgvector-ddl-code');
    if (ddlCode) ddlCode.innerText = data.ddl || '';
    showModal('pgvectorModal');
  } catch (err) {
    alert("Could not load pgvector schema: " + err.message);
  }
}

function copyPGVectorDDL() {
  const ddlCode = document.getElementById('pgvector-ddl-code');
  if (ddlCode) copyTextWithFeedback(ddlCode.innerText, null);
}

async function openCitationChunk(chunkId) {
  try {
    const res = await fetch(`/api/rag/chunk/${encodeURIComponent(chunkId)}`);
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || "Chunk citation not found.");

    const idEl = document.getElementById('citation-modal-chunk-id');
    const sourceEl = document.getElementById('citation-modal-source');
    const textEl = document.getElementById('citation-modal-text');

    if (idEl) idEl.innerText = data.chunk_id || data.id || chunkId;
    if (sourceEl) sourceEl.innerText = `Source: ${data.source_title} | Section: ${data.heading_path || 'General'} | Concept: ${data.concept_id || 'unknown'}`;
    if (textEl) textEl.innerText = data.content || '';

    showModal('citationModal');
  } catch (err) {
    alert("Citation details: " + err.message);
  }
}

async function executeIngestion() {
  const filename = document.getElementById('ingest-filename').value.trim() || 'notes.md';
  const content = document.getElementById('ingest-content').value.trim();
  const statusBox = document.getElementById('ingest-status-box');

  if (!content && !state.loadedSamplePdf) {
    alert('Please enter markdown content with headings to chunk and ingest.');
    return;
  }

  statusBox.className = 'p-2.5 rounded-lg text-xs font-mono bg-codex-card border border-codex-border text-codex-secondary block';
  statusBox.innerText = 'Semantic heading chunking & auto-linking in progress...';

  const payload = state.loadedSamplePdf && filename === state.loadedSamplePdf
    ? { sample_doc: state.loadedSamplePdf }
    : { filename, content };

  try {
    const res = await fetch('/api/rag/ingest', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const result = await res.json();
    if (!res.ok || result.error) {
      throw new Error(result.message || 'Document ingestion failed.');
    }

    const linked = Array.isArray(result.linked_concepts) ? result.linked_concepts : [];
    const headings = Array.isArray(result.heading_hierarchy) ? result.heading_hierarchy : [];
    const chunks = Array.isArray(result.chunks) ? result.chunks : [];

    statusBox.className = 'p-3 rounded-lg text-xs font-mono bg-emerald-950/20 border border-emerald-500/30 text-emerald-300 block space-y-2.5';
    statusBox.innerHTML = `
      <div class="font-bold flex items-center justify-between">
        <span>Ingested '${escapeHtml(result.filename)}' (${escapeHtml((result.format || 'markdown').toUpperCase())})</span>
        <span class="text-[10px] text-emerald-400">${result.chunks_extracted} chunks &bull; ${result.total_words || 0} words</span>
      </div>
      ${headings.length > 0 ? `
        <div class="text-[10px] text-zinc-400">
          <span class="text-zinc-500">Extracted Headings:</span>
          <div class="flex flex-wrap gap-1 mt-1">
            ${headings.map(h => `<span class="px-1.5 py-0.5 rounded bg-black/40 border border-zinc-800 text-cyan-300">${escapeHtml(h)}</span>`).join('')}
          </div>
        </div>
      ` : ''}
      <div class="text-[10px] text-zinc-400 pt-1 border-t border-emerald-500/20">
        <span class="text-emerald-400 font-bold">Auto-Linked DAG Concepts:</span> [${linked.map(l => `<span class="text-white">${escapeHtml(l)}</span>`).join(', ')}]
      </div>
      ${chunks.length > 0 ? `
        <div class="space-y-1.5 pt-1 border-t border-emerald-500/20 max-h-48 overflow-y-auto">
          <div class="text-[10px] text-zinc-400 font-bold">Chunk Auto-Linkage Trace:</div>
          ${chunks.map(ch => `
            <div class="p-2 rounded bg-black/40 border border-zinc-800/80 space-y-1">
              <div class="flex items-center justify-between text-[10px]">
                <span class="text-cyan-400 cursor-pointer hover:underline" onclick="openCitationChunk('${escapeHtml(ch.chunk_id)}')">${escapeHtml(ch.chunk_id)}</span>
                <span class="text-emerald-300">${escapeHtml(ch.concept_id)} (${Math.round((Number(ch.confidence) || 0.75) * 100)}%)</span>
              </div>
              <div class="text-[10px] text-zinc-400 truncate">${escapeHtml(ch.heading_path || '')}</div>
            </div>
          `).join('')}
        </div>
      ` : ''}
    `;
  } catch (err) {
    console.error('Ingestion error:', err);
    statusBox.className = 'p-2.5 rounded-lg text-xs font-mono bg-rose-950/20 border border-rose-500/30 text-rose-300 block';
    statusBox.innerText = err.message || 'Error ingesting document.';
  }
}

// ---------------------------------------------------------------------------
// 10. CRYPTOGRAPHIC AUDIT TRAIL (Milestone 2)
// ---------------------------------------------------------------------------
async function refreshAuditTrail() {
  try {
    const res = await fetch('/api/audit-trail');
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.message || 'Could not load audit trail.');
    }

    const fp = document.getElementById('audit-main-fingerprint');
    if (fp) fp.innerText = data.audit_hash || 'unavailable';

    const container = document.getElementById('audit-logs-container');
    if (!container) return;

    const evaluations = Array.isArray(data.recent_evaluations) ? data.recent_evaluations : [];
    if (evaluations.length === 0) {
      container.innerHTML = '<div class="p-3 text-xs text-codex-muted">No evaluations recorded yet in active session. Solve a Socratic question to generate a ledger entry.</div>';
      return;
    }

    container.innerHTML = evaluations.map(log => `
      <div class="p-3 rounded-lg bg-codex-card border border-codex-border space-y-1 font-mono text-xs">
        <div class="flex items-center justify-between text-[10px]">
          <span class="text-codex-secondary">${escapeHtml(log.concept_id || 'unknown')}</span>
          <span class="${log.is_correct ? 'text-emerald-400' : 'text-amber-400'}">
            ${log.is_correct ? 'Verified' : 'Needs Review'} (${Math.round((Number(log.score) || 0) * 100)}%)
          </span>
        </div>
        <p class="text-codex-text font-sans text-xs">${escapeHtml(log.question_asked || '')}</p>
        <div class="p-1.5 rounded bg-black/30 text-codex-secondary text-[11px] truncate">
          <span class="text-codex-muted">Answer:</span> ${escapeHtml(log.student_response || '')}
        </div>
        <div class="text-[10px] text-codex-muted flex justify-between pt-1 border-t border-codex-border">
          <span>Ledger Entry: ${escapeHtml(String(log.id || 'unknown').slice(0, 16))}...</span>
          <span>${log.timestamp ? new Date(log.timestamp).toLocaleTimeString() : 'now'}</span>
        </div>
      </div>
    `).join('');

  } catch (err) {
    console.error('Error fetching audit trail:', err);
    const container = document.getElementById('audit-logs-container');
    if (container) {
      container.innerHTML = `<div class="p-3 text-xs text-rose-400">${escapeHtml(err.message || 'Could not load audit trail.')}</div>`;
    }
  }
}

async function runTamperVerification() {
  const banner = document.getElementById('tamper-verification-banner');
  try {
    const res = await fetch('/api/audit-trail/verify');
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || "Verification failed.");

    if (banner) {
      banner.classList.remove('hidden');
      if (data.verified && !data.tamper_detected) {
        const verifiedCount = data.blocks_verified ?? data.total_records ?? 0;
        banner.className = "p-3 rounded-xl bg-emerald-950/40 border border-emerald-500/50 text-xs font-mono text-emerald-300 space-y-1";
        banner.innerHTML = `
          <div class="font-bold">
            Cryptographic Integrity Certified: Zero Tampering Detected
          </div>
          <div class="text-zinc-300 text-[11px]">
            All ${verifiedCount} assessment ledger blocks validated against SHA-256 root ledger.
          </div>
          <div class="text-[10px] text-zinc-500">Root Fingerprint: <code class="text-cyan-300">${escapeHtml(data.audit_hash)}</code></div>
        `;
      } else {
        banner.className = "p-3 rounded-xl bg-rose-950/40 border border-rose-500/50 text-xs font-mono text-rose-300";
        banner.innerHTML = `<span>Warning: Ledger hash mismatch or tamper detected!</span>`;
      }
    }
  } catch (err) {
    alert("Verification error: " + err.message);
  }
}

async function exportAuditReport() {
  try {
    const res = await fetch('/api/audit-trail/report');
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || "Failed to generate audit report.");

    const contentEl = document.getElementById('transcript-markdown-content');
    if (contentEl) contentEl.innerText = data.report_markdown || data.markdown || '';
    showModal('transcriptModal');
  } catch (err) {
    alert("Audit transcript export error: " + err.message);
  }
}

function copyTranscriptMarkdown() {
  const contentEl = document.getElementById('transcript-markdown-content');
  if (contentEl) copyTextWithFeedback(contentEl.innerText, null);
}

// ---------------------------------------------------------------------------
// 10B. OFFICIAL CERTIFICATE GENERATOR (Modal Preview, PNG Canvas & Print PDF)
// ---------------------------------------------------------------------------
async function openOfficialCertificate() {
  showModal('certificateModal');
  const lockedEl = document.getElementById('certificate-locked-state');
  const previewEl = document.getElementById('certificate-preview-wrapper');
  const actionsEl = document.getElementById('certificate-actions-bar');
  const setText = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.innerText = txt;
  };
  if (lockedEl) lockedEl.classList.add('hidden');
  if (previewEl) previewEl.classList.add('hidden');
  if (actionsEl) actionsEl.classList.add('hidden');
  state.lastCertificateData = null;

  try {
    const res = await fetch('/api/certificate');
    const cert = await res.json();
    if (res.status === 403 || cert.eligible === false || cert.is_full_completion === false) {
      const mastered = Number(cert.mastered_count || 0);
      const total = Number(cert.total_concepts || (state.curriculum || []).length || 8);
      const pct = Math.min(100, Math.round((mastered / Math.max(1, total)) * 100));
      setText('cert-locked-message', cert.message || `Complete all ${total} chapters with at least 70% mastery to unlock and generate your Official Certificate of Completion.`);
      setText('cert-locked-progress-label', `${mastered} / ${total} Chapters`);
      const bar = document.getElementById('cert-locked-progress-bar');
      if (bar) bar.style.width = `${pct}%`;
      if (lockedEl) lockedEl.classList.remove('hidden');
      return;
    }
    if (!res.ok || cert.error) {
      throw new Error(cert.message || 'Could not generate certificate.');
    }
    state.lastCertificateData = cert;
    renderOfficialCertificateModal(cert);
    if (previewEl) previewEl.classList.remove('hidden');
    if (actionsEl) actionsEl.classList.remove('hidden');
  } catch (err) {
    showToast(err.message || 'Could not load certificate.', 'error');
    setText('cert-locked-message', err.message || 'Certificate is currently unavailable.');
    if (lockedEl) lockedEl.classList.remove('hidden');
  }
}

function renderOfficialCertificateModal(cert) {
  const setText = (id, txt) => {
    const el = document.getElementById(id);
    if (el) el.innerText = txt;
  };
  setText('cert-issuer-name', String(cert.issuer_name || 'ArchaLearn Adaptive Python Academy').toUpperCase());
  setText('cert-title-text', cert.certificate_title || 'Certificate of Completion');
  setText('cert-subtitle-text', cert.certificate_subtitle || 'Mastery of Python Programming Fundamentals');
  setText('cert-recipient-name', cert.recipient_name || state.activeStudent?.name || 'Student');
  setText('cert-statement-text', cert.award_statement || '');
  setText('cert-metric-mastered', `${cert.mastered_count || 0} / ${cert.total_concepts || 8}`);
  setText('cert-metric-overall', `${cert.overall_mastery_pct || 0}%`);
  setText('cert-metric-checks', String(cert.total_assessments || 0));
  setText('cert-metric-date', cert.issued_date_display || '—');
  setText('cert-sig-hash', `SHA-256 Seal • ${cert.verification_audit_hash || '—'}`);
  setText('cert-meta-id', `Certificate ID: ${cert.certificate_id || '—'}`);
  setText('cert-meta-hash', `Audit Fingerprint: ${cert.verification_audit_hash || '—'}`);
}

function copyCertificateId(btnEl) {
  const id = state.lastCertificateData?.certificate_id || '';
  if (!id) {
    showToast('Open a certificate first.', 'warning');
    return;
  }
  copyTextWithFeedback(id, btnEl, 'Copy Verification ID');
}

function printOfficialCertificate() {
  const url = '/api/certificate?format=html';
  const win = window.open(url, '_blank', 'noopener');
  if (!win) {
    showToast('Pop-up blocked. Please allow pop-ups to print your certificate.', 'warning');
    return;
  }
  showToast('Opened official print view. Use Print / Save as PDF.', 'success');
}

function _wrapCanvasText(ctx, text, maxWidth) {
  const words = String(text || '').split(/\s+/);
  const lines = [];
  let line = '';
  for (const w of words) {
    const test = line ? `${line} ${w}` : w;
    if (ctx.measureText(test).width > maxWidth && line) {
      lines.push(line);
      line = w;
    } else {
      line = test;
    }
  }
  if (line) lines.push(line);
  return lines;
}

function downloadCertificatePng() {
  const cert = state.lastCertificateData;
  if (!cert) {
    showToast('Certificate data not loaded yet.', 'warning');
    return;
  }
  const W = 1600;
  const H = 1131;
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  // Ivory parchment background
  const bg = ctx.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, '#fffdf9');
  bg.addColorStop(1, '#f6efe0');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  // Subtle top gold glow
  const glow = ctx.createRadialGradient(W / 2, 140, 20, W / 2, 140, 620);
  glow.addColorStop(0, 'rgba(176, 138, 79, 0.14)');
  glow.addColorStop(1, 'rgba(176, 138, 79, 0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, W, H);

  // Outer espresso frame & inner gold frame
  ctx.strokeStyle = '#2c1a11';
  ctx.lineWidth = 7;
  ctx.strokeRect(42, 42, W - 84, H - 84);
  ctx.strokeStyle = '#b08a4f';
  ctx.lineWidth = 2.5;
  ctx.strokeRect(60, 60, W - 120, H - 120);

  // Gold corner ornaments
  const cs = 36;
  const corners = [
    [72, 72, 1, 1], [W - 72, 72, -1, 1],
    [72, H - 72, 1, -1], [W - 72, H - 72, -1, -1],
  ];
  ctx.strokeStyle = '#b08a4f';
  ctx.lineWidth = 4;
  for (const [cx, cy, dx, dy] of corners) {
    ctx.beginPath();
    ctx.moveTo(cx, cy + dy * cs);
    ctx.lineTo(cx, cy);
    ctx.lineTo(cx + dx * cs, cy);
    ctx.stroke();
  }

  ctx.textAlign = 'center';

  // Issuer header
  ctx.fillStyle = '#8c6630';
  ctx.font = 'bold 20px "Segoe UI", Arial, sans-serif';
  ctx.fillText(String(cert.issuer_name || 'ARCHALEARN ADAPTIVE PYTHON ACADEMY').toUpperCase(), W / 2, 148);
  ctx.fillStyle = '#6b4e3d';
  ctx.font = '17px "Segoe UI", Arial, sans-serif';
  ctx.fillText(String(cert.issuer_tagline || 'Neuro-Symbolic Intelligent Tutoring System'), W / 2, 180);

  // Main Title
  ctx.fillStyle = '#2c1a11';
  ctx.font = 'bold 68px Georgia, "Times New Roman", serif';
  ctx.fillText(String(cert.certificate_title || 'Certificate of Completion'), W / 2, 286);
  ctx.fillStyle = '#8c6630';
  ctx.font = 'bold 21px "Segoe UI", Arial, sans-serif';
  ctx.fillText(String(cert.certificate_subtitle || 'MASTERY OF PYTHON PROGRAMMING FUNDAMENTALS').toUpperCase(), W / 2, 326);

  // Divider
  const divGrad = ctx.createLinearGradient(W / 2 - 160, 0, W / 2 + 160, 0);
  divGrad.addColorStop(0, 'rgba(176,138,79,0)');
  divGrad.addColorStop(0.5, '#b08a4f');
  divGrad.addColorStop(1, 'rgba(176,138,79,0)');
  ctx.fillStyle = divGrad;
  ctx.fillRect(W / 2 - 160, 356, 320, 3);

  // Lead & Recipient Name
  ctx.fillStyle = '#5c4030';
  ctx.font = 'italic 26px Georgia, "Times New Roman", serif';
  ctx.fillText('This is to certify that', W / 2, 412);

  const recName = String(cert.recipient_name || 'Student');
  ctx.fillStyle = '#1a0f09';
  let nameFontSize = 66;
  ctx.font = `bold ${nameFontSize}px Georgia, "Times New Roman", serif`;
  while (ctx.measureText(recName).width > W - 300 && nameFontSize > 34) {
    nameFontSize -= 2;
    ctx.font = `bold ${nameFontSize}px Georgia, "Times New Roman", serif`;
  }
  ctx.fillText(recName, W / 2, 502);
  const nameLineHalf = Math.max(260, Math.min(540, ctx.measureText(recName).width / 2 + 48));
  ctx.strokeStyle = '#b08a4f';
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.moveTo(W / 2 - nameLineHalf, 522);
  ctx.lineTo(W / 2 + nameLineHalf, 522);
  ctx.stroke();

  // Award statement wrapped
  ctx.fillStyle = '#3f281c';
  ctx.font = '25px Georgia, "Times New Roman", serif';
  const stmtLines = _wrapCanvasText(ctx, cert.award_statement || '', 1140);
  stmtLines.slice(0, 3).forEach((ln, idx) => {
    ctx.fillText(ln, W / 2, 578 + idx * 36);
  });

  // Metric cards
  const metrics = [
    ['UNITS MASTERED', `${cert.mastered_count || 0} / ${cert.total_concepts || 8}`],
    ['OVERALL MASTERY', `${cert.overall_mastery_pct || 0}%`],
    ['VERIFIED CHECKS', String(cert.total_assessments || 0)],
    ['DATE ISSUED', String(cert.issued_date_display || '—')],
  ];
  const cardW = 240;
  const gap = 28;
  const startX = W / 2 - ((cardW * 4 + gap * 3) / 2);
  metrics.forEach(([k, v], i) => {
    const x = startX + i * (cardW + gap);
    ctx.fillStyle = 'rgba(176, 138, 79, 0.10)';
    ctx.strokeStyle = 'rgba(176, 138, 79, 0.45)';
    ctx.lineWidth = 1.5;
    ctx.fillRect(x, 730, cardW, 92);
    ctx.strokeRect(x, 730, cardW, 92);
    ctx.fillStyle = '#7a5836';
    ctx.font = 'bold 14px "Segoe UI", Arial, sans-serif';
    ctx.fillText(k, x + cardW / 2, 764);
    ctx.fillStyle = '#2c1a11';
    ctx.font = 'bold 24px "Segoe UI", Arial, sans-serif';
    ctx.fillText(v, x + cardW / 2, 800);
  });

  // Seal & Signatures
  const sigY = 958;
  ctx.strokeStyle = '#2c1a11';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(190, sigY);
  ctx.lineTo(540, sigY);
  ctx.moveTo(W - 540, sigY);
  ctx.lineTo(W - 190, sigY);
  ctx.stroke();

  ctx.fillStyle = '#2c1a11';
  ctx.font = 'bold 19px "Segoe UI", Arial, sans-serif';
  ctx.fillText('Curriculum Verification Engine', 365, sigY + 28);
  ctx.fillText('Academic Integrity Ledger', W - 365, sigY + 28);
  ctx.fillStyle = '#6b4e3d';
  ctx.font = '15px "Segoe UI", Arial, sans-serif';
  ctx.fillText('AST Execution & BKT Mastery Gate', 365, sigY + 52);
  ctx.fillText(`SHA-256 Seal · ${cert.verification_audit_hash || '—'}`, W - 365, sigY + 52);

  // Center Gold Seal
  const sealX = W / 2;
  const sealY = sigY - 8;
  const sealGrad = ctx.createRadialGradient(sealX, sealY, 10, sealX, sealY, 64);
  sealGrad.addColorStop(0, '#fcf6e8');
  sealGrad.addColorStop(1, '#e6cf9e');
  ctx.fillStyle = sealGrad;
  ctx.beginPath();
  ctx.arc(sealX, sealY, 64, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = '#8c6630';
  ctx.lineWidth = 3;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(sealX, sealY, 54, 0, Math.PI * 2);
  ctx.strokeStyle = '#b08a4f';
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.fillStyle = '#462819';
  ctx.font = 'bold 13px "Segoe UI", Arial, sans-serif';
  ctx.fillText('VERIFIED', sealX, sealY - 14);
  ctx.font = 'bold 18px "Segoe UI", Arial, sans-serif';
  ctx.fillText('SHA-256', sealX, sealY + 7);
  ctx.font = 'bold 13px "Segoe UI", Arial, sans-serif';
  ctx.fillText('OFFICIAL', sealX, sealY + 27);

  // Bottom Meta Line
  ctx.strokeStyle = 'rgba(176, 138, 79, 0.45)';
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(110, 1034);
  ctx.lineTo(W - 110, 1034);
  ctx.stroke();
  ctx.fillStyle = '#6b4e3d';
  ctx.font = '15px "Courier New", monospace';
  ctx.textAlign = 'left';
  ctx.fillText(`Certificate ID: ${cert.certificate_id || '—'}`, 110, 1060);
  ctx.textAlign = 'center';
  ctx.fillText(`Mastery Gate Threshold: ${cert.mastery_threshold_pct || 70}%`, W / 2, 1060);
  ctx.textAlign = 'right';
  ctx.fillText(`Audit Fingerprint: ${cert.verification_audit_hash || '—'}`, W - 110, 1060);

  const slug = recName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'student';
  const a = document.createElement('a');
  a.download = `ArchaLearn_Certificate_${slug}.png`;
  a.href = canvas.toDataURL('image/png');
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  showToast(`Downloaded official certificate for ${recName}!`, 'success');
}

// ---------------------------------------------------------------------------
// 11. SOCRATIC LAB MULTI-TURN DIALOGUE (Milestone 1)
// ---------------------------------------------------------------------------
function currentSocraticQuestion() {
  const q = state.conceptQuestions && state.conceptQuestions[0];
  if (q && q.prompt) return q.prompt;
  const lesson = state.lessons[state.activeConcept];
  if (lesson && lesson.diagnostic_prompt) return lesson.diagnostic_prompt;
  return `Explain the mechanics of ${state.activeConcept} in Python.`;
}

async function switchSocraticConcept(conceptId) {
  if (!conceptId) return;
  state.activeConcept = conceptId;
  try {
    const qRes = await fetch(`/api/questions/${encodeURIComponent(conceptId)}`);
    if (qRes.ok) {
      const qData = await qRes.json();
      if (qData && Array.isArray(qData.questions) && qData.questions.length > 0) {
        state.conceptQuestions = qData.questions;
        state.currentQuestionIdx = 0;
      }
    }
  } catch (err) {
    console.warn('Could not load questions for Socratic switch:', err);
  }
  initSocraticLab(true);
  renderSocraticLab();
}

function initSocraticLab(forceReset = false) {
  if (!forceReset && state.socraticChat.length > 0 && state.socraticConcept === state.activeConcept) {
    return;
  }
  state.socraticConcept = state.activeConcept;
  state.socraticQuestion = currentSocraticQuestion();
  state.socraticChat = [
    {
      role: 'tutor',
      text: `Welcome to the Socratic Diagnostic Lab. I guide you through Python execution order and memory models. Let's start with ${state.activeConcept}:\n\n${state.socraticQuestion}`
    }
  ];
}

function renderSocraticLab(isThinking = false) {
  const container = document.getElementById('socratic-thread-container');
  if (!container) return;

  container.innerHTML = `
    <div class="space-y-3 pb-4">
      ${state.socraticChat.map(msg => `
        <div class="flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'} msg-enter">
          <div class="max-w-xl p-3.5 rounded-xl text-xs ${
            msg.role === 'user'
              ? 'bg-[#2a2a30] text-white border border-codex-border'
              : 'bg-codex-card text-zinc-200 border border-codex-border'
          }">
            <div class="text-[10px] font-mono text-codex-muted mb-1 uppercase">${msg.role === 'user' ? 'You' : 'Tutor'}</div>
            <p class="leading-relaxed whitespace-pre-wrap">${escapeHtml(msg.text)}</p>
          </div>
        </div>
      `).join('')}
      ${isThinking ? `
        <div class="flex items-start msg-enter">
          <div class="px-3.5 py-2.5 rounded-xl bg-codex-card border border-codex-border text-cyan-400 flex items-center space-x-1.5 text-xs font-mono">
            <span>Thinking</span>
            <span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>
          </div>
        </div>
      ` : ''}
    </div>

    <div class="pt-3 border-t border-codex-border">
      <div class="flex items-center space-x-2">
        <input id="socratic-chat-input" type="text"
          placeholder="Explain your thinking to the tutor..."
          class="flex-1 bg-[#18181c] border border-codex-border rounded-lg px-3 py-2 text-xs text-codex-text placeholder-codex-muted focus:border-codex-borderFocus"
          onkeydown="if(event.key==='Enter') sendSocraticMessage()">
        <button onclick="sendSocraticMessage()"
          class="px-4 py-2 rounded-lg bg-white text-black text-xs font-medium hover:bg-zinc-200 transition cursor-pointer">
          Send
        </button>
      </div>
    </div>
  `;
}

async function sendSocraticMessage() {
  const input = document.getElementById('socratic-chat-input');
  if (!input) return;
  const text = input.value.trim();
  if (!text) return;
  input.value = '';

  state.socraticChat.push({ role: 'user', text });
  renderSocraticLab(true);

  try {
    const res = await fetch('/api/evaluate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        concept_id: state.activeConcept,
        student_answer: text,
        // Send the exact question displayed in the chat so the evaluator
        // grades this answer against the same prompt, not a different one.
        question_prompt: state.socraticQuestion || currentSocraticQuestion(),
      })
    });
    const result = await res.json();

    if (!res.ok || result.error) {
      state.socraticChat.push({
        role: 'tutor',
        text: `I could not evaluate that answer: ${result.message || 'the evaluator returned an error.'}`
      });
      renderSocraticLab();
      return;
    }

    let responseText = result.feedback || result.diagnosis || 'Your answer was recorded.';
    if (result.misconception_detected) {
      responseText += `\n\n[Diagnosed Misconception: ${result.misconception_detected}]`;
    }
    state.socraticChat.push({ role: 'tutor', text: responseText });
    renderSocraticLab();

    // Socratic evaluations update mastery on the server too; keep the sidebar
    // and frontier in sync instead of showing a stale percentage.
    try {
      await fetchSystemStatus();
      await fetchCurriculum();
    } catch (refreshErr) {
      console.warn('Could not refresh mastery after Socratic evaluation:', refreshErr);
    }

  } catch (err) {
    state.socraticChat.push({ role: 'tutor', text: `I could not evaluate that answer: ${err.message || 'connection error'}.` });
    renderSocraticLab();
  }
}

// ---------------------------------------------------------------------------
// 12. GLOBAL COCKPIT CONTROLLER
// ---------------------------------------------------------------------------
function submitGlobalCockpit() {
  const input = document.getElementById('global-cockpit-input');
  if (!input) return;
  const rawVal = input.value.trim();
  if (!rawVal) return;
  input.value = '';

  // Navigation shortcuts only match a complete command. Answer text such as
  // "x = y overwrites memory" must be graded, not treated as "open RAM".
  const commands = [
    [/^(?:open|show|go to|view|jump to)?\s*(?:swap|memory|ram)$/i, 'ram'],
    [/^(?:open|show|go to|view|jump to)?\s*(?:plan|schedule|30\/60\/10)$/i, 'plan'],
    [/^(?:open|show|go to|view|jump to)?\s*(?:audit|ledger|hash)$/i, 'audit'],
    [/^(?:open|show|go to|view|jump to)?\s*(?:dag|graph|topo(?:logical)?)$/i, 'dag'],
    [/^(?:open|show|go to|view|jump to)?\s*(?:socratic|chat|dialogue)$/i, 'socratic'],
    [/^(?:open|show|go to|view|jump to)?\s*(?:rag|search|ingest)$/i, 'rag'],
  ];
  for (const [pattern, view] of commands) {
    if (pattern.test(rawVal)) {
      showView(view);
      return;
    }
  }

  // Otherwise send the answer to the active lesson with its original casing.
  showView('lessons');
  const answerInput = document.getElementById('lesson-answer-input');
  if (answerInput) {
    answerInput.value = rawVal;
    submitLessonAnswer();
  }
}

function requestAnalogyQuick() {
  showView('lessons');
  const analogyBox = document.getElementById('lesson-analogy-name');
  if (analogyBox) {
    analogyBox.scrollIntoView({ behavior: 'smooth' });
  }
}

async function copyCode() {
  const codeEl = document.getElementById('lesson-code-block');
  const code = codeEl ? codeEl.innerText : '';
  const btnEl = document.getElementById('btn-copy-code');
  await copyTextWithFeedback(code, btnEl, 'Copy Code');
}

// ---------------------------------------------------------------------------
// 13. MODALS
// ---------------------------------------------------------------------------
function showModal(id) {
  const m = document.getElementById(id);
  if (m) m.classList.remove('hidden');
}

function hideModal(id) {
  const m = document.getElementById(id);
  if (m) m.classList.add('hidden');
}

async function openStudentModal() {
  syncEvaluatorModeUI();
  applyViewModePreference();
  showModal('studentModal');
  const list = document.getElementById('modal-students-list');
  if (!list) return;

  const student = state.activeStudent || { name: 'Student', target_goal: 'Master Python from fundamentals' };
  const masteredCount = (state.frontier?.mastered || []).length;
  const totalCount = (state.curriculum || []).length || 8;
  const activeObj = (state.curriculum || []).find(c => c.id === state.activeConcept);
  const activeTitle = activeObj ? activeObj.title.split('(')[0].trim() : state.activeConcept;
  const qTotal = (state.conceptQuestions || []).length || 1;
  const qNum = Math.min(qTotal, (state.currentQuestionIdx || 0) + 1);

  // Show ONLY the current signed-in learner's status (no directory listing other students)
  const handleHtml = student.username
    ? `<div class="text-[11px] font-mono text-cyan-300">ID / USN: ${escapeHtml(student.username)}</div>`
    : '';
  list.innerHTML = `
    <div class="p-3 rounded-xl border border-cyan-500/40 bg-cyan-950/15 space-y-2">
      <div class="flex items-center justify-between gap-2">
        <span class="text-sm font-semibold text-white truncate">${escapeHtml(student.name || 'Student')}</span>
        <span class="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 shrink-0">ACTIVE SESSION</span>
      </div>
      ${handleHtml}
      <div class="text-[11px] text-codex-secondary">${escapeHtml(student.target_goal || 'Master Python from fundamentals')}</div>
      <div class="grid grid-cols-2 gap-2 pt-1.5 border-t border-cyan-500/20 text-[11px] font-mono">
        <div class="p-2 rounded bg-black/30">
          <div class="text-[10px] text-codex-muted">Chapters Mastered</div>
          <div class="text-emerald-300 font-semibold">${masteredCount} / ${totalCount}</div>
        </div>
        <div class="p-2 rounded bg-black/30">
          <div class="text-[10px] text-codex-muted">Resume Spot</div>
          <div class="text-cyan-300 font-semibold truncate" title="${escapeHtml(activeTitle)}">${escapeHtml(activeTitle)} (Q${qNum}/${qTotal})</div>
        </div>
      </div>
    </div>
    <button type="button" onclick="switchAccountViaNameGate()"
      class="w-full py-1.5 rounded-lg bg-[#202026] hover:bg-[#2a2a32] text-zinc-200 border border-codex-border text-xs font-mono transition cursor-pointer">
      ⇄ Sign Out / Switch Account
    </button>
  `;
}

async function switchAccountViaNameGate() {
  try {
    await fetch('/api/auth/logout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
  } catch (e) {}
  hideModal('studentModal');
  const fullNameInput = document.getElementById('auth-fullname-input');
  const usernameInput = document.getElementById('auth-username-input');
  const passwordInput = document.getElementById('auth-password-input');
  const err = document.getElementById('name-gate-error');
  if (err) err.classList.add('hidden');
  if (fullNameInput) fullNameInput.value = '';
  if (usernameInput) usernameInput.value = '';
  if (passwordInput) passwordInput.value = '';
  showModal('nameGateModal');
  setAuthMode('login');
}

function applyGuidedPracticeAnswer(btnEl) {
  const ans = btnEl?.dataset?.answer || '';
  const input = document.getElementById('lesson-answer-input');
  if (input && ans) {
    input.value = ans;
    input.focus();
    showToast('Worked answer placed into box — review it and click Evaluate Answer.', 'info');
  }
}

function openConceptInLiveTracer(conceptId) {
  const presetMap = {
    'py.variables': 'rebinding',
    'py.lists_sequences': 'lists',
    'py.for_loops': 'for_loop',
    'py.functions': 'functions',
  };
  showView('ram');
  loadTracerPreset(presetMap[conceptId] || 'rebinding', true);
}

async function skipPastGuidedQuestion(qId) {
  await syncCursor(state.activeConcept, state.currentQuestionIdx);
  if (qId) {
    try {
      await fetch('/api/students/cursor', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ concept_id: state.activeConcept, question_id: qId, reset_failure: true })
      });
      if (state.sessionCursor?.consecutive_failures) {
        state.sessionCursor.consecutive_failures[qId] = 0;
      }
    } catch (e) {}
  }
  nextQuestion();
}

async function switchStudent(studentId) {
  if (!studentId) return;
  const list = document.getElementById('modal-students-list');
  if (list) list.querySelectorAll('button').forEach(btn => { btn.disabled = true; });

  try {
    const res = await fetch('/api/students/switch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ student_id: studentId })
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.message || 'Could not switch learner.');
    }

    hideModal('studentModal');
    await fetchSystemStatus();
    await fetchCurriculum();
    await loadLesson(state.activeConcept);
    initSocraticLab(true);
    if (state.activeView === 'dag') renderDAGView();
    if (state.activeView === 'plan') await refreshDailyPlan();
    if (state.activeView === 'audit') await refreshAuditTrail();
    if (state.activeView === 'socratic') renderSocraticLab();
  } catch (err) {
    if (list) {
      list.innerHTML = `<div class="p-2 text-xs text-rose-400">${escapeHtml(err.message || 'Could not switch learner.')}</div>`;
    }
  }
}


// ---------------------------------------------------------------------------
// 11. LIVE STEP-BY-STEP PYTHON EXECUTION TRACER & FOCUSED STUDENT VIEW MODE
// ---------------------------------------------------------------------------
const TRACER_PRESETS = {
  rebinding: "a = 10\nb = a\na = 25\nprint('a:', a, 'b:', b)",
  lists: "nums = [1, 2, 3]\nalias = nums\nnums.append(99)\nprint('nums:', nums, 'alias:', alias)",
  for_loop: "total = 0\nfor i in range(1, 5):\n    total = total + i\nprint('sum =', total)",
  functions: "def double_it(n):\n    result = n * 2\n    return result\n\nans = double_it(7)\nprint('ans =', ans)"
};

let tracerState = {
  steps: [],
  currentIndex: 0
};

function loadTracerPreset(key, autoRun = true) {
  const input = document.getElementById('tracer-code-input');
  if (!input) return;
  input.value = TRACER_PRESETS[key] || TRACER_PRESETS.rebinding;
  if (autoRun) runCodeTracer();
}

async function runCodeTracer() {
  const input = document.getElementById('tracer-code-input');
  const stage = document.getElementById('tracer-stage');
  const controls = document.getElementById('tracer-controls');
  const errBox = document.getElementById('tracer-error-box');
  if (!input) return;

  const code = input.value;
  if (!code.trim()) return;

  if (errBox) errBox.classList.add('hidden');
  try {
    const res = await fetch('/api/memory/trace', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, max_steps: 80 })
    });
    const data = await res.json();
    if (!res.ok || data.error && !Array.isArray(data.steps)) {
      throw new Error(data.error || data.message || 'Trace failed.');
    }

    tracerState.steps = Array.isArray(data.steps) ? data.steps : [];
    tracerState.currentIndex = 0;

    if (tracerState.steps.length > 0) {
      if (stage) stage.classList.remove('hidden');
      if (controls) controls.classList.remove('hidden');
      renderTracerFrame(0);
    }

    if (data.error) {
      if (errBox) {
        errBox.classList.remove('hidden');
        errBox.innerText = data.error;
      }
    }
  } catch (err) {
    if (errBox) {
      errBox.classList.remove('hidden');
      errBox.innerText = err.message || 'Error executing trace.';
    }
  }
}

function stepTracer(delta) {
  if (!tracerState.steps.length) return;
  const nextIdx = Math.max(0, Math.min(tracerState.steps.length - 1, tracerState.currentIndex + delta));
  tracerState.currentIndex = nextIdx;
  renderTracerFrame(nextIdx);
}

function renderTracerFrame(idx) {
  const frame = tracerState.steps[idx];
  if (!frame) return;

  const badge = document.getElementById('tracer-step-badge');
  const lineEl = document.getElementById('tracer-current-line');
  const frameEl = document.getElementById('tracer-frame-label');
  const varsEl = document.getElementById('tracer-vars-list');
  const heapEl = document.getElementById('tracer-heap-list');
  const stdoutEl = document.getElementById('tracer-stdout-box');

  if (badge) badge.innerText = `Step ${idx + 1} / ${tracerState.steps.length}`;
  if (lineEl) lineEl.innerText = `Line ${frame.lineno}: ${frame.code_line || ''}`;
  if (frameEl) {
    const retSuffix = frame.return_value !== undefined ? ` -> return ${frame.return_value}` : '';
    frameEl.innerText = `Frame: ${frame.frame}${retSuffix}`;
  }
  if (stdoutEl) stdoutEl.innerText = frame.stdout ? frame.stdout : '(no output yet)';

  if (varsEl) {
    const vars = Array.isArray(frame.variables) ? frame.variables : [];
    varsEl.innerHTML = vars.length === 0
      ? '<span class="text-zinc-500 text-[11px]">No variables bound yet</span>'
      : vars.map(v => `
        <div class="flex items-center justify-between px-2 py-1 rounded ${v.changed ? 'bg-emerald-950/40 border border-emerald-500/40 text-emerald-200' : 'bg-black/40 border border-zinc-800 text-zinc-300'} text-[11px]">
          <span class="font-semibold">${escapeHtml(v.name)}</span>
          <span class="truncate max-w-[130px]" title="${escapeHtml(v.value)}">${escapeHtml(v.value)} <span class="text-zinc-500 text-[9px]">${escapeHtml(v.address)}</span></span>
        </div>
      `).join('');
  }

  if (heapEl) {
    const heap = Array.isArray(frame.heap) ? frame.heap : [];
    heapEl.innerHTML = heap.length === 0
      ? '<span class="text-zinc-500 text-[11px]">Heap empty</span>'
      : heap.map(h => `
        <div class="flex items-center justify-between px-2 py-1 rounded bg-black/40 border border-zinc-800 text-[11px] text-zinc-300">
          <span class="text-cyan-300">${escapeHtml(h.address)}</span>
          <span class="truncate max-w-[140px]">${escapeHtml(h.type)}: ${escapeHtml(h.value)}</span>
        </div>
      `).join('');
  }
}

function applyViewModePreference() {
  const focusOnly = localStorage.getItem('archalearn_focus_mode') === '1';
  ['rag', 'audit'].forEach(viewName => {
    const tab = document.querySelector(`[data-nav-view="${viewName}"]`);
    const sideBtn = document.getElementById(`nav-btn-${viewName}`);
    if (tab) tab.classList.toggle('hidden', focusOnly);
    if (sideBtn) sideBtn.classList.toggle('hidden', focusOnly);
  });
  const btn = document.getElementById('modal-view-mode-btn');
  if (btn) {
    btn.innerText = focusOnly ? 'Focused Student' : 'Full Workspace';
  }
  if (focusOnly && (state.activeView === 'rag' || state.activeView === 'audit')) {
    showView('home');
  }
}

function togglePortfolioViewMode() {
  const current = localStorage.getItem('archalearn_focus_mode') === '1';
  localStorage.setItem('archalearn_focus_mode', current ? '0' : '1');
  applyViewModePreference();
  showToast(
    current ? 'Full Workspace tabs enabled (Study Notes & Transcript).' : 'Focused Student mode enabled.',
    'info'
  );
}


// ---------------------------------------------------------------------------
// 12. DARK / LIGHT THEME TOGGLE & ANIMATION
// ---------------------------------------------------------------------------
function applyThemeClasses(isLight) {
  document.documentElement.classList.toggle('theme-light', isLight);
  const btn = document.getElementById('theme-toggle-btn');
  if (btn) {
    btn.setAttribute('aria-pressed', String(isLight));
    btn.setAttribute('aria-label', isLight ? 'Switch to dark mode' : 'Switch to light mode');
    btn.setAttribute('title', isLight ? 'Switch to dark mode' : 'Switch to light mode');
  }
}

function applySavedTheme() {
  const saved = localStorage.getItem('archalearn_theme') || 'dark';
  applyThemeClasses(saved === 'light');
}

function toggleTheme() {
  const nextIsLight = !document.documentElement.classList.contains('theme-light');
  localStorage.setItem('archalearn_theme', nextIsLight ? 'light' : 'dark');

  const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const btn = document.getElementById('theme-toggle-btn');

  if (!prefersReduced && typeof document.startViewTransition === 'function' && btn) {
    const rect = btn.getBoundingClientRect();
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    const maxRadius = Math.hypot(
      Math.max(cx, window.innerWidth - cx),
      Math.max(cy, window.innerHeight - cy)
    );

    const transition = document.startViewTransition(() => {
      applyThemeClasses(nextIsLight);
    });

    transition.ready.then(() => {
      document.documentElement.animate(
        {
          clipPath: [
            `circle(0px at ${cx}px ${cy}px)`,
            `circle(${maxRadius}px at ${cx}px ${cy}px)`
          ]
        },
        {
          duration: 420,
          easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
          pseudoElement: '::view-transition-new(root)'
        }
      );
    }).catch(() => {});
  } else {
    document.documentElement.classList.add('theme-anim');
    applyThemeClasses(nextIsLight);
    window.setTimeout(() => {
      document.documentElement.classList.remove('theme-anim');
    }, 350);
  }

  showToast(nextIsLight ? 'Switched to Light Theme' : 'Switched to Dark Theme', 'info');
}

// ---------------------------------------------------------------------------
// 13. RE-LOGIN TODAY STUDY RECALL CHECK & REPORT GENERATOR
// ---------------------------------------------------------------------------
let activeRecallChallenge = null;
let lastRecallReportMarkdown = '';

function maybeShowRecallModal(challenge) {
  if (!challenge || !challenge.concept_id || !challenge.prompt) return;
  const studentKey = state.activeStudent?.student_id || 'student';
  const sessionKey = `archalearn_recall_done_${studentKey}`;
  if (sessionStorage.getItem(sessionKey) === '1') return;

  activeRecallChallenge = challenge;
  const qPhase = document.getElementById('recall-question-phase');
  const rPhase = document.getElementById('recall-report-phase');
  const summaryEl = document.getElementById('recall-context-summary');
  const badgeEl = document.getElementById('recall-concept-badge');
  const promptEl = document.getElementById('recall-question-prompt');
  const hintEl = document.getElementById('recall-hint-row');
  const inputEl = document.getElementById('recall-answer-input');

  if (qPhase) qPhase.classList.remove('hidden');
  if (rPhase) rPhase.classList.add('hidden');
  if (summaryEl) {
    const studiedList = Array.isArray(challenge.studied_concepts_today) ? challenge.studied_concepts_today.join(', ') : challenge.concept_title;
    summaryEl.innerText = `You practiced ${challenge.attempts_today || 1} check(s) today (${studiedList}). Answer this quick recall prompt to verify retention and generate your progress report.`;
  }
  if (badgeEl) badgeEl.innerText = `${challenge.concept_title} (${challenge.current_mastery_pct || 0}% current)`;
  if (promptEl) promptEl.innerText = challenge.prompt;
  if (hintEl) {
    if (challenge.hint) {
      hintEl.innerText = `Hint: ${challenge.hint}`;
      hintEl.classList.remove('hidden');
    } else {
      hintEl.classList.add('hidden');
    }
  }
  if (inputEl) inputEl.value = '';
  showModal('recallModal');
}

function skipRecallCheck() {
  const studentKey = state.activeStudent?.student_id || 'student';
  sessionStorage.setItem(`archalearn_recall_done_${studentKey}`, '1');
  hideModal('recallModal');
}

async function submitRecallAnswer() {
  if (!activeRecallChallenge) return;
  const input = document.getElementById('recall-answer-input');
  const btn = document.getElementById('recall-submit-btn');
  const answer = input ? input.value.trim() : '';
  if (!answer) {
    showToast('Please enter a recall response or click Skip to Lesson.', 'warning');
    return;
  }
  if (btn) { btn.disabled = true; btn.innerText = 'Checking & Building Report...'; }

  try {
    const res = await fetch('/api/students/recall-submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        concept_id: activeRecallChallenge.concept_id,
        question_id: activeRecallChallenge.question_id,
        question_prompt: activeRecallChallenge.prompt,
        student_answer: answer
      })
    });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.message || 'Recall submission failed.');

    const studentKey = state.activeStudent?.student_id || 'student';
    sessionStorage.setItem(`archalearn_recall_done_${studentKey}`, '1');

    const qPhase = document.getElementById('recall-question-phase');
    const rPhase = document.getElementById('recall-report-phase');
    const banner = document.getElementById('recall-result-banner');
    const statsGrid = document.getElementById('recall-report-stats');
    const mdPre = document.getElementById('recall-report-markdown');

    const rr = data.recall_result || {};
    const rs = data.report_summary || {};
    lastRecallReportMarkdown = data.report_markdown || '';

    if (qPhase) qPhase.classList.add('hidden');
    if (rPhase) rPhase.classList.remove('hidden');

    if (banner) {
      banner.className = rr.is_correct
        ? 'p-3 rounded-xl border border-emerald-500/40 bg-emerald-950/30 text-xs space-y-1'
        : 'p-3 rounded-xl border border-amber-500/40 bg-amber-950/30 text-xs space-y-1';
      banner.innerHTML = `
        <div class="font-mono font-bold ${rr.is_correct ? 'text-emerald-400' : 'text-amber-400'}">
          ${rr.is_correct ? 'Recall Verified' : 'Needs Review'} (${Math.round((Number(rr.score) || 0) * 100)}%)
        </div>
        <p class="text-codex-text leading-relaxed">${escapeHtml(rr.feedback || rr.diagnosis || '')}</p>
      `;
    }

    if (statsGrid) {
      statsGrid.innerHTML = `
        <div class="p-2 rounded-lg bg-[#18181c] border border-codex-border">
          <div class="text-[9px] text-codex-muted">RECALL SCORE</div>
          <div class="text-sm font-bold text-cyan-300">${Math.round((Number(rr.score) || 0) * 100)}%</div>
        </div>
        <div class="p-2 rounded-lg bg-[#18181c] border border-codex-border">
          <div class="text-[9px] text-codex-muted">TOPIC MASTERY</div>
          <div class="text-sm font-bold text-emerald-300">${rr.updated_mastery_pct || 0}%</div>
        </div>
        <div class="p-2 rounded-lg bg-[#18181c] border border-codex-border">
          <div class="text-[9px] text-codex-muted">CHAPTERS DONE</div>
          <div class="text-sm font-bold text-white">${rs.mastered_count || 0}/${rs.total_concepts || 8}</div>
        </div>
        <div class="p-2 rounded-lg bg-[#18181c] border border-codex-border">
          <div class="text-[9px] text-codex-muted">AUDIT SEAL</div>
          <div class="text-xs font-bold text-cyan-400 truncate">${escapeHtml(String(rs.audit_hash || '').slice(0, 8))}</div>
        </div>
      `;
    }

    if (mdPre) mdPre.innerText = lastRecallReportMarkdown;
    await fetchSystemStatus();
    await fetchCurriculum();
  } catch (err) {
    showToast(err.message || 'Could not evaluate recall check.', 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.innerText = 'Check Recall & Create Report'; }
  }
}

async function copyRecallReport(btnEl) {
  await copyTextWithFeedback(lastRecallReportMarkdown, btnEl, 'Copy Report');
}

function downloadRecallReport() {
  if (!lastRecallReportMarkdown) return;
  const blob = new Blob([lastRecallReportMarkdown], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  const slug = (state.activeStudent?.name || 'student').toLowerCase().replace(/[^a-z0-9]+/g, '_');
  a.href = url;
  a.download = `archalearn_recall_report_${slug}.md`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  showToast('Downloaded recall report (.md).', 'success');
}
