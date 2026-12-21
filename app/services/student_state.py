"""
Student State & Mastery Engine:
Maintains the student's epistemic state across concepts.
Uses mathematical knowledge tracing to update mastery and confidence
based on concrete assessment evidence, not self-reported sentiment.
"""
import math
import uuid
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple, Any

from app.models.student import StudentProfile, ConceptMastery, AssessmentLog


class StudentStateService:
    def __init__(self, profile: StudentProfile, repository: Optional[Any] = None):
        self.profile = profile
        self.repository = repository
        self.mastery_map: Dict[str, ConceptMastery] = {}
        self.assessment_history: List[AssessmentLog] = []
        self.last_mastery_breakdowns: Dict[str, Dict[str, Any]] = {}

        if self.repository is not None:
            self.repository.save_profile(profile)
            self.mastery_map = self.repository.load_mastery_map(profile.student_id)
            self.assessment_history = self.repository.load_assessment_history(profile.student_id)

    def get_or_create_mastery(self, concept_id: str) -> ConceptMastery:
        """Fetch mastery record for a concept, initializing with 0 if unseen."""
        if concept_id not in self.mastery_map:
            self.mastery_map[concept_id] = ConceptMastery(concept_id=concept_id)
        return self.mastery_map[concept_id]

    def record_assessment(
        self,
        concept_id: str,
        question: str,
        student_response: str,
        score: float,
        detected_misconceptions: Optional[List[str]] = None,
        feedback: str = ""
    ) -> Tuple[ConceptMastery, AssessmentLog]:
        """
        Updates concept mastery using Hybrid Bayesian Knowledge Tracing (BKT)
        blended with evidence-weighted Exponential Moving Average (EMA) and
        explicit misconception penalties.

        BKT Parameters:
            P(L_0) = 0.15 (prior probability of latent mastery)
            P(T)   = 0.30 (learning transition probability per attempt)
            P(S)   = 0.10 (slip probability)
            P(G)   = 0.20 (lucky guess probability)

        Confidence increases monotonically with observation count:
            confidence = 1.0 - e^(-0.45 * attempts)
        """
        detected_misconceptions = detected_misconceptions or []
        record = self.get_or_create_mastery(concept_id)
        now = datetime.now(timezone.utc)

        # 1. Update attempt counters
        record.attempts_count += 1
        is_correct = score >= 0.75
        if is_correct:
            record.success_count += 1

        # 2. Hybrid BKT + Evidence-Weighted Mastery Calculation
        p_init = 0.15
        p_transit = 0.20
        p_slip = 0.10
        p_guess = 0.22

        prior = p_init if (record.attempts_count == 1 and record.mastery == 0.0) else record.mastery
        prev_mastery = record.mastery
        if is_correct:
            num = prior * (1.0 - p_slip)
            den = num + (1.0 - prior) * p_guess
            posterior = num / max(1e-6, den)
            bkt_next = posterior + (1.0 - posterior) * p_transit
        else:
            num = prior * p_slip
            den = num + (1.0 - prior) * (1.0 - p_guess)
            posterior = num / max(1e-6, den)
            bkt_next = posterior + (1.0 - posterior) * (p_transit * 0.20)

        # Forgiving recovery EMA rate once learner has solved >= 3 checkpoints after earlier slips
        is_recovery_win = (
            is_correct
            and not detected_misconceptions
            and record.success_count >= 3
            and prev_mastery < 0.65
        )
        alpha = 0.58 if is_recovery_win else 0.35
        ema_next = ((1.0 - alpha) * prev_mastery) + (alpha * score)
        blended_mastery = (0.35 * bkt_next) + (0.65 * ema_next)

        # Misconception penalty: cognitive bugs reduce mastery immediately
        misconception_penalty = len(detected_misconceptions) * 0.12
        updated_mastery = max(0.0, min(1.0, blended_mastery - misconception_penalty))

        # Protect proven understanding: repeated wrong tries on a tricky question
        # should soften downward rather than erasing prior solved questions down to 0%.
        if not is_correct and record.success_count > 0:
            proven_floor = min(0.45, 0.20 * record.success_count)
            cushioned = max(updated_mastery, max(proven_floor, prev_mastery - 0.10))
            updated_mastery = min(max(prev_mastery, proven_floor), cushioned)

        record.mastery = round(updated_mastery, 4)

        # 3. Statistical Confidence Calibration
        # As student solves more problems, the system's certainty in the mastery score rises.
        record.confidence = round(1.0 - math.exp(-0.45 * record.attempts_count), 4)

        score_tier = (
            "Full Mechanism" if score >= 0.85 else
            "Verified Pass" if score >= 0.70 else
            "Partial Credit" if score >= 0.35 else
            "Needs Repair"
        )
        self.last_mastery_breakdowns[concept_id] = {
            "model_type": "White-Box Hybrid BKT + EMA (Zero-Log Parametric)",
            "cold_start": record.attempts_count == 1,
            "attempts_count": record.attempts_count,
            "score": round(score, 4),
            "score_tier": score_tier,
            "prior_mastery": round(prior, 4),
            "bkt_posterior": round(posterior, 4),
            "bkt_next": round(bkt_next, 4),
            "ema_next": round(ema_next, 4),
            "blended_before_penalty": round(blended_mastery, 4),
            "misconception_penalty": round(misconception_penalty, 4),
            "final_mastery": record.mastery,
            "confidence": record.confidence,
            "parameters": {
                "p_init": p_init,
                "p_transit": p_transit,
                "p_slip": p_slip,
                "p_guess": p_guess,
                "ema_alpha": alpha,
                "bkt_weight": 0.35,
                "ema_weight": 0.65,
            },
        }
        record.last_practiced = now

        # 4. Active Misconceptions State
        # If student succeeded without errors, clear old active misconceptions
        if is_correct and not detected_misconceptions:
            record.active_misconceptions = []
        else:
            # Merge new misconceptions
            existing = set(record.active_misconceptions)
            existing.update(detected_misconceptions)
            record.active_misconceptions = sorted(list(existing))

        # 5. DSR-Calibrated Spaced Repetition Scheduling
        if is_correct and not detected_misconceptions:
            interval_days = max(1, round(math.pow(2, min(record.success_count, 5)) / max(0.5, self.profile.pace_rate)))
        else:
            interval_days = 1  # Remediate tomorrow if failed or misconception active

        record.next_review_due = now + timedelta(days=interval_days)

        # 6. Immutable Assessment Log
        log = AssessmentLog(
            id=str(uuid.uuid4()),
            student_id=self.profile.student_id,
            concept_id=concept_id,
            question_asked=question,
            student_response=student_response,
            is_correct=is_correct,
            score=score,
            detected_misconceptions=detected_misconceptions,
            evaluator_feedback=feedback,
            timestamp=now
        )
        self.assessment_history.append(log)

        if self.repository is not None:
            self.repository.save_mastery(self.profile.student_id, record)
            self.repository.save_assessment_log(log)

        return record, log
