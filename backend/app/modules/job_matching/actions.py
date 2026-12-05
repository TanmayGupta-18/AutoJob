"""Deterministic recommended actions and a human-readable summary."""

from __future__ import annotations

from typing import Any

from app.modules.job_matching.models import ComponentScore, RequirementAssessment


def _names(items: list[RequirementAssessment], n: int = 4) -> str:
    names = [a.requirement for a in items[:n]]
    extra = len(items) - len(names)
    return ", ".join(names) + (f" (+{extra} more)" if extra > 0 else "")


def build_actions(assessments: list[RequirementAssessment], components: list[ComponentScore]) -> list[dict[str, Any]]:
    by = {c.name: c for c in components}
    skills = [a for a in assessments if a.kind == "skill"]
    key = lambda a: (a.importance != "required",)  # noqa: E731 - required first, stable otherwise
    missing = sorted([a for a in skills if a.verdict == "MISSING"], key=key)
    partial = sorted([a for a in skills if a.verdict == "PARTIAL"], key=key)
    unknown = sorted([a for a in assessments if a.verdict == "UNKNOWN" and a.kind == "skill"], key=key)
    actions: list[dict[str, Any]] = []

    req_missing = [a for a in missing if a.importance == "required"]
    if req_missing:
        actions.append({
            "type": "close_skill_gap", "priority": "high",
            "title": f"Close required skill gaps: {_names(req_missing, 3)}",
            "detail": "Build a small project or take a focused course, then add it to your profile with evidence.",
            "skills": [a.requirement for a in req_missing[:5]],
        })
    if unknown:
        actions.append({
            "type": "add_evidence", "priority": "medium",
            "title": f"Add evidence if you have it: {_names(unknown, 4)}",
            "detail": "Your profile doesn't mention these, so they are unverified (not counted as gaps). "
                      "Add them to Skills or describe them in a project or role.",
            "skills": [a.requirement for a in unknown[:6]],
        })
    if partial:
        actions.append({
            "type": "strengthen_skill", "priority": "medium",
            "title": f"Strengthen partial matches: {_names(partial, 3)}",
            "detail": "Highlight the closest related work and quantify depth (years, scale, outcomes).",
            "skills": [a.requirement for a in partial[:5]],
        })
    pref_missing = [a for a in missing if a.importance == "preferred"]
    if pref_missing:
        actions.append({
            "type": "nice_to_have", "priority": "low",
            "title": f"Optional extras: {_names(pref_missing, 3)}",
            "detail": "Preferred skills; worth learning only after the required ones.",
            "skills": [a.requirement for a in pref_missing[:5]],
        })
    quals = [a for a in assessments if a.kind == "qualification" and a.verdict in ("MISSING", "PARTIAL")]
    if quals:
        actions.append({
            "type": "qualification", "priority": "medium",
            "title": f"Qualification check: {_names(quals, 2)}",
            "detail": "Confirm whether equivalent experience or certifications are accepted before applying.",
            "skills": [],
        })
    exp = by.get("experience")
    if exp and exp.score is not None and exp.score < 100 and "unknown" not in exp.note:
        actions.append({
            "type": "experience_gap", "priority": "medium", "title": "Experience is below the stated minimum",
            "detail": exp.note + " Emphasise relevant projects and impact in your resume.", "skills": [],
        })
    loc = by.get("location")
    if loc and loc.score is not None and loc.score <= 40:
        actions.append({
            "type": "location", "priority": "low", "title": "Location mismatch",
            "detail": loc.note + " Check relocation or remote options.", "skills": [],
        })
    if not actions:
        matched = [a.requirement for a in skills if a.verdict == "MATCHED"][:4]
        actions.append({
            "type": "apply", "priority": "high", "title": "Strong fit — tailor your resume and apply",
            "detail": "Lead with: " + (", ".join(matched) or "your most relevant experience") + ".", "skills": matched,
        })
    return actions


def build_summary(label: str, score: float, assessments: list[RequirementAssessment], confidence: float) -> str:
    skills = [a for a in assessments if a.kind == "skill"]
    n = len(skills)
    count = lambda v: sum(a.verdict == v for a in skills)  # noqa: E731
    text = f"{label.capitalize()} match ({score:.0f}%)."
    if n:
        text += (f" {count('MATCHED')} of {n} skills matched, {count('PARTIAL')} partial, "
                 f"{count('MISSING')} missing, {count('UNKNOWN')} not verifiable from your profile.")
    if confidence < 0.5 and n:
        text += " Low confidence: add more detail to your profile to sharpen this score."
    return text
