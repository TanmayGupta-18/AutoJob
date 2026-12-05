"""Deterministic (lexical + rule-based) matching and semantic classification helpers.

Core principle: absence of profile evidence is UNKNOWN. MISSING is reserved for (a) skills the
user explicitly rejected, (b) a confident LLM "missing" verdict on an adequately filled
profile, (c) all evidence being semantically unrelated on an adequately filled profile, and
(d) a clearly lower degree level than required.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.ai.embeddings.similarity import cosine
from app.modules.job_matching.models import (
    Candidate,
    Evidence,
    QualificationRequirement,
    RequirementAssessment,
    SkillRequirement,
)
from app.modules.job_matching.skills import skill_pattern

NARRATIVE_KINDS = ("experience", "project", "certification", "summary", "education")


def _snippet(text: str, start: int, end: int, width: int = 90) -> str:
    lo, hi = max(0, start - width), min(len(text), end + width)
    prefix, suffix = ("…" if lo else ""), ("…" if hi < len(text) else "")
    return f"{prefix}{text[lo:hi].strip()}{suffix}"


def lexical_skill_match(req: SkillRequirement, cand: Candidate) -> RequirementAssessment | None:
    base = dict(requirement=req.name, kind="skill", importance=req.importance)
    canon = req.canonical

    for skill in cand.skills:
        if skill.canonical != canon:
            continue
        ev = Evidence(
            source="skill",
            label=skill.name,
            snippet=" · ".join(
                x for x in [skill.proficiency, f"{skill.years:g} yrs" if skill.years else None,
                            f"{skill.verification_status.lower()}"] if x
            ),
        )
        if req.min_years and skill.years is not None and skill.years < req.min_years:
            return RequirementAssessment(
                **base, verdict="PARTIAL", credit=0.6, method="exact", confidence=0.9, evidence=[ev],
                reasoning=f"Has {skill.name} ({skill.years:g} yrs) but the role asks for {req.min_years:g}+ yrs.",
            )
        return RequirementAssessment(
            **base, verdict="MATCHED", credit=1.0, method="exact", confidence=1.0, evidence=[ev],
            reasoning=f"{skill.name} is listed in your profile skills.",
        )

    if canon in cand.rejected_skills:
        return RequirementAssessment(
            **base, verdict="MISSING", credit=0.0, method="rejected", confidence=1.0,
            reasoning="You marked this skill as not yours in your profile.",
        )

    pattern = skill_pattern(canon)
    hits: list[Evidence] = []
    for unit in cand.units:
        m = pattern.search(unit.text)
        if m and unit.kind in NARRATIVE_KINDS:
            hits.append(Evidence(source=unit.kind, label=unit.label, snippet=_snippet(unit.text, m.start(), m.end())))
        if len(hits) == 2:
            break
    if hits:
        return RequirementAssessment(
            **base, verdict="MATCHED", credit=0.9, method="text_mention", confidence=0.85, evidence=hits,
            reasoning=f"{req.name} is mentioned in your {hits[0].source} history.",
        )
    return None


# ---- qualifications ----------------------------------------------------------------------
_LEVELS: tuple[tuple[int, str, re.Pattern[str]], ...] = (
    (4, "doctorate", re.compile(r"\b(?:ph\.?\s?d|doctorate|doctoral)\b", re.I)),
    (3, "master's", re.compile(
        r"\b(?:master'?s?|m\.?\s?tech|m\.?\s?sc|mba|mca)\b|(?-i:\bM\.E\.?(?!\w)|\bM\.S\.?(?!\w)|\bME\b|\bMS\b)", re.I)),
    (2, "bachelor's", re.compile(
        r"\b(?:bachelor'?s?|b\.?\s?tech|b\.?\s?sc|bca|b\.?\s?com|undergraduate)\b|(?-i:\bB\.E\.?(?!\w)|\bB\.S\.?(?!\w)|\bBE\b|\bBS\b)", re.I)),
    (1, "diploma", re.compile(r"\bdiploma\b", re.I)),
)
_GENERIC_DEGREE = re.compile(r"\b(?:degree|graduate)\b", re.I)
_STOP = {"with", "from", "that", "this", "have", "years", "year", "experience", "certification",
         "certified", "preferred", "required", "related", "field", "equivalent", "knowledge", "strong"}


def _levels_in(text: str) -> list[int]:
    found = [lvl for lvl, _n, pat in _LEVELS if pat.search(text)]
    if not found and _GENERIC_DEGREE.search(text):
        found = [2]  # an unspecified "degree" is read as bachelor's level
    return found


def assess_qualification(q: QualificationRequirement, cand: Candidate) -> RequirementAssessment:
    imp = "required" if q.mandatory else "preferred"
    base = dict(requirement=q.text, kind="qualification", importance=imp)
    edu = [u for u in cand.units if u.kind == "education"]
    req_levels = _levels_in(q.text)
    if req_levels:
        need = min(req_levels)
        if not edu:
            return RequirementAssessment(
                **base, verdict="UNKNOWN", method="rule",
                reasoning="No education recorded in your profile, so this can't be verified.",
            )
        have_levels = [lvl for u in edu for lvl in _levels_in(f"{u.label} {u.text}")]
        if not have_levels:
            return RequirementAssessment(
                **base, verdict="UNKNOWN", method="rule",
                reasoning="Your education entries don't state a degree level.",
                evidence=[Evidence(source="education", label=edu[0].label, snippet=edu[0].text[:160])],
            )
        have = max(have_levels)
        ev = [Evidence(source="education", label=u.label, snippet=u.text[:160]) for u in edu[:2]]
        if have >= need:
            return RequirementAssessment(**base, verdict="MATCHED", credit=1.0, method="rule",
                                         confidence=0.9, evidence=ev, reasoning="Your education meets the degree level.")
        if need - have == 1:
            return RequirementAssessment(**base, verdict="PARTIAL", credit=0.5, method="rule",
                                         confidence=0.8, evidence=ev, reasoning="Your highest degree is one level below the requirement.")
        return RequirementAssessment(**base, verdict="MISSING", credit=0.0, method="rule", confidence=0.8,
                                     evidence=ev, reasoning="Your highest recorded degree is well below the requirement.")

    tokens = {t for t in re.findall(r"[a-z0-9+#.]{4,}", q.text.lower()) if t not in _STOP}
    pool = [u for u in cand.units if u.kind in ("certification", "education", "experience", "project")]
    if tokens:
        for unit in pool:
            blob = f"{unit.label} {unit.text}".lower()
            if sum(t in blob for t in tokens) / len(tokens) >= 0.6:
                return RequirementAssessment(
                    **base, verdict="MATCHED", credit=0.9, method="rule", confidence=0.7,
                    evidence=[Evidence(source=unit.kind, label=unit.label, snippet=unit.text[:160])],
                    reasoning="Found matching wording in your profile.",
                )
    return RequirementAssessment(**base, verdict="UNKNOWN", method="rule",
                                 reasoning="Nothing in your profile confirms or contradicts this.")


# ---- semantic ----------------------------------------------------------------------------
@dataclass
class EvidenceVector:
    source: str
    label: str
    snippet: str
    vector: list[float]


def top_semantic_evidence(req_vec: list[float], pool: list[EvidenceVector], k: int = 3) -> list[Evidence]:
    scored = sorted(((cosine(req_vec, e.vector), e) for e in pool), key=lambda t: t[0], reverse=True)
    return [
        Evidence(source=e.source, label=e.label, snippet=e.snippet[:200], similarity=round(sim, 3))
        for sim, e in scored[:k]
    ]
