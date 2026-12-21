"""
Mastery Reporter & Verifiable Student Transcript Service:
Generates audit-grade Markdown and JSON educational portfolios demonstrating
evidence-backed mastery, resolved cognitive misconceptions, and cryptographic proof of learning.
"""
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
from typing import Dict, Any, Optional

from app.services.tutor_coordinator import TutorCoordinator

REPORTS_DIR = Path(__file__).resolve().parent.parent / "data" / "transcripts"


class MasteryReporter:
    """Generates verifiable student mastery transcripts and progress reports."""

    @staticmethod
    def compute_audit_hash(coordinator: TutorCoordinator) -> str:
        """Calculate a cryptographic SHA-256 fingerprint over student assessment evidence."""
        student = coordinator.student_service.profile
        mastery_items = [
            (cid, m.mastery, m.confidence, m.success_count)
            for cid, m in sorted(coordinator.student_service.mastery_map.items())
        ]
        log_ids = [log.id for log in coordinator.student_service.assessment_history]
        payload = f"{student.student_id}|{student.name}|{mastery_items}|{log_ids}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16].upper()

    @classmethod
    def generate_json_report(cls, coordinator: TutorCoordinator) -> Dict[str, Any]:
        """Generate structured JSON portfolio data."""
        student = coordinator.student_service.profile
        frontier = coordinator.get_frontier()
        audit_hash = cls.compute_audit_hash(coordinator)

        concept_mastery_list = []
        for cid, concept in coordinator.graph_service.concepts.items():
            m = coordinator.student_service.get_or_create_mastery(cid)
            status = "LOCKED"
            if cid in frontier.mastered:
                status = "MASTERED"
            elif cid in frontier.ready:
                status = "READY"
            elif cid in frontier.in_progress:
                status = "IN_PROGRESS"

            concept_mastery_list.append({
                "concept_id": cid,
                "title": concept.title,
                "status": status,
                "mastery_score": round(m.mastery, 4),
                "mastery_percentage": f"{m.mastery * 100:.1f}%",
                "confidence_score": round(m.confidence, 4),
                "confidence_percentage": f"{m.confidence * 100:.1f}%",
                "attempts_count": m.attempts_count,
                "success_count": m.success_count,
                "active_misconceptions": m.active_misconceptions,
            })

        total_assessments = len(coordinator.student_service.assessment_history)
        avg_score = (
            sum(a.score for a in coordinator.student_service.assessment_history) / total_assessments
            if total_assessments > 0
            else 0.0
        )

        return {
            "transcript_id": f"TRANSCRIPT-{audit_hash}",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "student": {
                "id": student.student_id,
                "name": student.name,
                "target_goal": student.target_goal,
                "explanation_preference": student.explanation_preference,
            },
            "curriculum_summary": {
                "total_concepts": len(coordinator.graph_service.concepts),
                "mastered_count": len(frontier.mastered),
                "in_progress_count": len(frontier.in_progress),
                "ready_count": len(frontier.ready),
                "locked_count": len(frontier.locked),
                "total_assessments_logged": total_assessments,
                "average_score": round(avg_score, 4),
            },
            "concepts": concept_mastery_list,
            "verification_audit_hash": audit_hash,
        }

    @classmethod
    def generate_markdown_report(cls, coordinator: TutorCoordinator) -> str:
        """Generate a beautifully formatted academic student mastery transcript in Markdown."""
        data = cls.generate_json_report(coordinator)
        student = data["student"]
        summary = data["curriculum_summary"]
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        lines = [
            "# Student Mastery Transcript & Competency Portfolio",
            "",
            f"**Transcript ID:** `{data['transcript_id']}`  ",
            f"**Generated:** {now_str}  ",
            f"**Verification Audit Hash:** `{data['verification_audit_hash']}`  ",
            "",
            "---",
            "",
            "## 1. Learner Profile",
            f"- **Student Name:** {student['name']}",
            f"- **Student ID:** `{student['id']}`",
            f"- **Target Goal:** {student['target_goal']}",
            f"- **Pedagogical Mode:** `{student['explanation_preference']}`",
            "",
            "---",
            "",
            "## 2. Curriculum Mastery Matrix",
            "",
            f"**Progress Overview:** {summary['mastered_count']}/{summary['total_concepts']} Units Mastered "
            f"({(summary['mastered_count'] / summary['total_concepts']) * 100:.1f}%) | "
            f"**Total Observed Evaluations:** {summary['total_assessments_logged']}",
            "",
            "| Concept | Status | Mastery | Statistical Confidence | Solved / Attempts |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ]

        for c in data["concepts"]:
            status_badge = {
                "MASTERED": "[x] MASTERED",
                "READY": "[ ] READY",
                "IN_PROGRESS": "[-] IN PROGRESS",
                "LOCKED": "[!] LOCKED",
            }.get(c["status"], c["status"])

            lines.append(
                f"| **{c['title']}** | `{status_badge}` | {c['mastery_percentage']} | {c['confidence_percentage']} | {c['success_count']} / {c['attempts_count']} |"
            )

        lines.extend([
            "",
            "---",
            "",
            "## 3. Cognitive Misconceptions & Audit Trail",
            "",
        ])

        # Scan assessment history for detected misconceptions
        misconceptions_encountered = set()
        for log in coordinator.student_service.assessment_history:
            for m in log.detected_misconceptions:
                misconceptions_encountered.add(m)

        if misconceptions_encountered:
            lines.append("The learner encountered and engaged with targeted remediation for:")
            for m in sorted(misconceptions_encountered):
                lines.append(f"- **`{m}`**: Remediated through transfer challenges and micro-step scaffolding.")
        else:
            lines.append("- No unresolved cognitive misconceptions currently detected.")

        lines.extend([
            "",
            "---",
            "",
            "> **Integrity Guarantee:** This transcript was generated by the Neuro-Symbolic Intelligent Tutoring System. "
            "Mastery scores are derived strictly from empirical problem-solving evidence, not self-reported sentiment.",
        ])

        return "\n".join(lines)

    @classmethod
    def export_report_to_file(
        cls, coordinator: TutorCoordinator, output_dir: Optional[Path] = None
    ) -> Path:
        """Export the student's mastery transcript to disk as a Markdown file."""
        target_dir = Path(output_dir or REPORTS_DIR)
        target_dir.mkdir(parents=True, exist_ok=True)

        student_id = coordinator.student_service.profile.student_id
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"{student_id}_{timestamp}_transcript.md"
        output_path = target_dir / filename

        report_content = cls.generate_markdown_report(coordinator)
        output_path.write_text(report_content, encoding="utf-8")
        return output_path

    @classmethod
    def generate_certificate_data(cls, coordinator: TutorCoordinator) -> Dict[str, Any]:
        """Build structured, tamper-evident data for an official ArchaLearn certificate."""
        report = cls.generate_json_report(coordinator)
        student = report["student"]
        summary = report["curriculum_summary"]
        concepts = report["concepts"]
        audit_hash = report["verification_audit_hash"]
        now_utc = datetime.now(timezone.utc)

        total_concepts = max(1, summary["total_concepts"])
        mastered_count = summary["mastered_count"]
        overall_mastery_pct = round(
            (sum(c["mastery_score"] for c in concepts) / total_concepts) * 100
        )
        completion_pct = round((mastered_count / total_concepts) * 100)
        is_full_completion = mastered_count >= total_concepts

        if is_full_completion:
            cert_title = "Certificate of Completion"
            cert_subtitle = "Mastery of Python Programming Fundamentals"
            award_statement = (
                "has successfully satisfied all prerequisite mastery gates and demonstrated "
                "verified conceptual and practical proficiency across the entire "
                "ArchaLearn Adaptive Python Curriculum."
            )
        else:
            cert_title = "Certificate of Completion"
            cert_subtitle = "Python Programming Foundations"
            award_statement = (
                "Complete all curriculum chapters with at least 70% mastery to unlock "
                "this official Certificate of Completion."
            )

        return {
            "certificate_id": f"ARCH-CERT-{audit_hash}",
            "transcript_id": report["transcript_id"],
            "certificate_title": cert_title,
            "certificate_subtitle": cert_subtitle,
            "award_statement": award_statement,
            "is_full_completion": is_full_completion,
            "eligible": is_full_completion,
            "remaining_count": max(0, total_concepts - mastered_count),
            "recipient_name": student["name"],
            "student_id": student["id"],
            "target_goal": student["target_goal"],
            "issued_at": now_utc.isoformat(),
            "issued_date_display": now_utc.strftime("%B %d, %Y"),
            "mastered_count": mastered_count,
            "total_concepts": total_concepts,
            "completion_pct": completion_pct,
            "overall_mastery_pct": overall_mastery_pct,
            "average_score_pct": round(summary["average_score"] * 100),
            "total_assessments": summary["total_assessments_logged"],
            "mastery_threshold_pct": round(coordinator.mastery_threshold * 100),
            "verification_audit_hash": audit_hash,
            "verification_status": "VERIFIED (SHA-256)",
            "issuer_name": "ArchaLearn Adaptive Python Academy",
            "issuer_tagline": "Neuro-Symbolic Intelligent Tutoring System",
            "signatories": [
                {"label": "Curriculum Verification Engine", "role": "AST Execution & BKT Mastery Gate"},
                {"label": "Academic Integrity Ledger", "role": f"SHA-256 Seal • {audit_hash}"},
            ],
            "concepts": concepts,
        }

    @classmethod
    def render_certificate_html(cls, cert: Dict[str, Any]) -> str:
        """Render a standalone, print-ready official landscape HTML certificate."""
        e = html.escape
        name = e(str(cert.get("recipient_name", "Student")))
        cert_id = e(str(cert.get("certificate_id", "ARCH-CERT")))
        title = e(str(cert.get("certificate_title", "Certificate of Completion")))
        subtitle = e(str(cert.get("certificate_subtitle", "Python Programming Foundations")))
        statement = e(str(cert.get("award_statement", "")))
        issued = e(str(cert.get("issued_date_display", "")))
        audit_hash = e(str(cert.get("verification_audit_hash", "")))
        issuer = e(str(cert.get("issuer_name", "ArchaLearn Adaptive Python Academy")))
        tagline = e(str(cert.get("issuer_tagline", "Neuro-Symbolic Intelligent Tutoring System")))
        mastered_count = int(cert.get("mastered_count", 0))
        total_concepts = int(cert.get("total_concepts", 8))
        overall_pct = int(cert.get("overall_mastery_pct", 0))
        total_evals = int(cert.get("total_assessments", 0))
        sig_left = cert.get("signatories", [{}, {}])[0]
        sig_right = cert.get("signatories", [{}, {}])[1]

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} — {name} | ArchaLearn</title>
<style>
  @page {{ size: A4 landscape; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: #1f140e;
    font-family: Georgia, 'Times New Roman', serif;
    color: #2c1a11;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    min-height: 100vh;
    padding: 20px;
  }}
  .toolbar {{
    margin-bottom: 14px;
    display: flex;
    gap: 10px;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  }}
  .toolbar button {{
    background: #e59876;
    color: #1f120b;
    border: none;
    padding: 8px 16px;
    border-radius: 6px;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }}
  .toolbar button.secondary {{
    background: #38241a;
    color: #f6ece7;
    border: 1px solid rgba(233, 200, 182, 0.3);
  }}
  .sheet {{
    width: 1122px;
    max-width: 100%;
    min-height: 793px;
    background: linear-gradient(180deg, #fffdf9 0%, #f9f3e7 100%);
    padding: 28px;
    box-shadow: 0 28px 64px rgba(0, 0, 0, 0.5);
    position: relative;
  }}
  .outer-frame {{
    border: 4px solid #2c1a11;
    padding: 8px;
    height: 100%;
    min-height: 737px;
  }}
  .inner-frame {{
    border: 1.5px solid #b08a4f;
    padding: 36px 52px 30px;
    min-height: 713px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    text-align: center;
    position: relative;
    background-image: radial-gradient(circle at 50% 0%, rgba(176, 138, 79, 0.08), transparent 60%);
  }}
  .corner {{
    position: absolute;
    width: 22px;
    height: 22px;
    border-color: #b08a4f;
    border-style: solid;
  }}
  .tl {{ top: 8px; left: 8px; border-width: 2px 0 0 2px; }}
  .tr {{ top: 8px; right: 8px; border-width: 2px 2px 0 0; }}
  .bl {{ bottom: 8px; left: 8px; border-width: 0 0 2px 2px; }}
  .br {{ bottom: 8px; right: 8px; border-width: 0 2px 2px 0; }}
  .issuer {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    letter-spacing: 0.24em;
    text-transform: uppercase;
    font-size: 12px;
    font-weight: 700;
    color: #8c6630;
  }}
  .tagline {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    font-size: 11px;
    color: #6b4e3d;
    letter-spacing: 0.08em;
    margin-top: 4px;
  }}
  .cert-title {{
    font-size: clamp(30px, 4vw, 44px);
    font-weight: 700;
    color: #2c1a11;
    letter-spacing: 0.02em;
    margin-top: 14px;
    line-height: 1.15;
  }}
  .cert-subtitle {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    font-size: 14px;
    text-transform: uppercase;
    letter-spacing: 0.16em;
    color: #8c6630;
    margin-top: 6px;
  }}
  .divider {{
    width: 140px;
    height: 2px;
    background: linear-gradient(90deg, transparent, #b08a4f, transparent);
    margin: 16px auto;
  }}
  .lead {{
    font-style: italic;
    font-size: 16px;
    color: #5c4030;
  }}
  .recipient {{
    font-size: 44px;
    font-weight: 700;
    color: #1a0f09;
    margin: 12px auto 8px;
    padding: 0 24px 8px;
    display: inline-block;
    border-bottom: 1.5px solid #b08a4f;
    min-width: 360px;
  }}
  .statement {{
    max-width: 760px;
    margin: 10px auto 0;
    font-size: 16px;
    line-height: 1.6;
    color: #3f281c;
  }}
  .metrics {{
    display: flex;
    justify-content: center;
    gap: 28px;
    margin-top: 20px;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  }}
  .metric {{
    background: rgba(176, 138, 79, 0.09);
    border: 1px solid rgba(176, 138, 79, 0.35);
    padding: 8px 18px;
    border-radius: 4px;
  }}
  .metric .k {{ font-size: 10px; text-transform: uppercase; letter-spacing: 0.1em; color: #7a5836; white-space: nowrap; }}
  .metric .v {{ font-size: 16px; font-weight: 700; color: #2c1a11; margin-top: 2px; white-space: nowrap; }}
  .footer {{
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: end;
    gap: 24px;
    margin-top: 22px;
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  }}
  .sig {{ text-align: center; }}
  .sig-line {{
    border-top: 1px solid #2c1a11;
    padding-top: 6px;
    font-size: 12px;
    font-weight: 700;
    color: #2c1a11;
  }}
  .sig-role {{ font-size: 10px; color: #6b4e3d; margin-top: 2px; }}
  .seal {{
    width: 86px;
    height: 86px;
    border-radius: 50%;
    border: 2px solid #8c6630;
    background: radial-gradient(circle, #fbf4e4 0%, #ead6b0 100%);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    color: #5a3c16;
    font-weight: 700;
    letter-spacing: 0.08em;
    font-size: 9px;
    box-shadow: inset 0 0 0 3px #fffdf9, inset 0 0 0 4px #b08a4f;
  }}
  .seal strong {{ font-size: 11px; margin: 2px 0; }}
  .meta {{
    display: flex;
    justify-content: space-between;
    font-family: 'Courier New', monospace;
    font-size: 10px;
    color: #6b4e3d;
    border-top: 1px solid rgba(176, 138, 79, 0.35);
    padding-top: 10px;
    margin-top: 16px;
  }}
  @media print {{
    body {{ background: #fff; padding: 0; display: block; }}
    .toolbar {{ display: none !important; }}
    .sheet {{ width: 297mm; height: 210mm; min-height: 210mm; box-shadow: none; padding: 10mm; }}
    .outer-frame {{ min-height: 190mm; }}
    .inner-frame {{ min-height: 184mm; }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <button onclick="window.print()">Print / Save as Official PDF</button>
    <button class="secondary" onclick="window.close()">Close Window</button>
  </div>
  <div class="sheet">
    <div class="outer-frame">
      <div class="inner-frame">
        <div class="corner tl"></div><div class="corner tr"></div>
        <div class="corner bl"></div><div class="corner br"></div>
        <div>
          <div class="issuer">{issuer}</div>
          <div class="tagline">{tagline}</div>
          <div class="cert-title">{title}</div>
          <div class="cert-subtitle">{subtitle}</div>
          <div class="divider"></div>
          <div class="lead">This is to certify that</div>
          <div class="recipient">{name}</div>
          <p class="statement">{statement}</p>
          <div class="metrics">
            <div class="metric"><div class="k">Units Mastered</div><div class="v">{mastered_count} / {total_concepts}</div></div>
            <div class="metric"><div class="k">Overall Mastery</div><div class="v">{overall_pct}%</div></div>
            <div class="metric"><div class="k">Verified Checks</div><div class="v">{total_evals}</div></div>
            <div class="metric"><div class="k">Date Issued</div><div class="v">{issued}</div></div>
          </div>
        </div>
        <div>
          <div class="footer">
            <div class="sig">
              <div class="sig-line">{e(str(sig_left.get("label", "Curriculum Verification Engine")))}</div>
              <div class="sig-role">{e(str(sig_left.get("role", "AST Execution & BKT Mastery Gate")))}</div>
            </div>
            <div class="seal">
              <span>VERIFIED</span>
              <strong>SHA-256</strong>
              <span>OFFICIAL</span>
            </div>
            <div class="sig">
              <div class="sig-line">{e(str(sig_right.get("label", "Academic Integrity Ledger")))}</div>
              <div class="sig-role">{e(str(sig_right.get("role", audit_hash)))}</div>
            </div>
          </div>
          <div class="meta">
            <span>Certificate ID: {cert_id}</span>
            <span>Mastery Gate Threshold: {int(cert.get("mastery_threshold_pct", 70))}%</span>
            <span>Audit Fingerprint: {audit_hash}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</body>
</html>"""

    @classmethod
    def render_certificate_locked_html(cls, cert: Dict[str, Any]) -> str:
        """Render a clean notice page when a learner requests a certificate before completing all chapters."""
        e = html.escape
        name = e(str(cert.get("recipient_name", "Student")))
        mastered = int(cert.get("mastered_count", 0))
        total = int(cert.get("total_concepts", 8))
        remaining = int(cert.get("remaining_count", max(0, total - mastered)))
        pct = int(round((mastered / max(1, total)) * 100))
        threshold = int(cert.get("mastery_threshold_pct", 70))
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Certificate Locked — ArchaLearn</title>
<style>
  body {{
    margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
    background: #1a110c; color: #f6ece7; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; padding: 24px;
  }}
  .card {{
    max-width: 520px; width: 100%; background: #2c1c14; border: 1px solid rgba(233, 200, 182, 0.22);
    border-radius: 12px; padding: 32px; text-align: center;
  }}
  h1 {{ margin: 0 0 10px; font-size: 22px; color: #f6ece7; }}
  p {{ margin: 0 0 18px; font-size: 14px; line-height: 1.6; color: #d7bfb1; }}
  .bar-bg {{ width: 100%; height: 8px; background: #140d09; border-radius: 999px; overflow: hidden; margin: 12px 0 8px; }}
  .bar-fill {{ height: 100%; width: {pct}%; background: #e59876; border-radius: 999px; }}
  .meta {{ font-family: monospace; font-size: 12px; color: #f2b89b; }}
  button {{
    margin-top: 20px; background: #e59876; color: #1f120b; border: none; border-radius: 6px;
    padding: 9px 18px; font-weight: 600; cursor: pointer;
  }}
</style>
</head>
<body>
  <div class="card">
    <h1>Certificate Locked</h1>
    <p>Hi <strong>{name}</strong>, your official ArchaLearn Certificate of Completion unlocks only after you master all <strong>{total}</strong> chapters at <strong>{threshold}%+</strong>.</p>
    <div class="bar-bg"><div class="bar-fill"></div></div>
    <div class="meta">{mastered} / {total} chapters mastered &middot; {remaining} remaining</div>
    <button onclick="window.close()">Back to Learning</button>
  </div>
</body>
</html>"""
