"""Explainable scoring engine. Pure Python; every number traces to a component and a note.

Overall = weighted mean of the components that could be computed (weights renormalised over
available components). Per-requirement credit: MATCHED 1.0 (or the stored partial strength),
PARTIAL ~0.5, UNKNOWN = ``unknown_credit`` (neutral-low: not a gap, but not proven either),
MISSING 0.0. ``confidence`` reports how much of the requirement weight was actually verifiable.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.modules.job_matching.models import (
    Candidate,
    ComponentScore,
    ExtractedRequirements,
    RequirementAssessment,
)
from app.modules.job_matching.skills import normalize_text


@dataclass(frozen=True)
class ScoringConfig:
    weights: dict[str, float] = field(
        default_factory=lambda: {
            "skills": 0.45, "semantic": 0.20, "experience": 0.15, "qualifications": 0.10, "location": 0.10,
        }
    )
    unknown_credit: float = 0.35
    preferred_weight: float = 0.4
    required_share: float = 0.8  # share of the skills component driven by required skills
    semantic_floor: float = 0.35  # cosine mapped to 0
    semantic_ceiling: float = 0.85  # cosine mapped to 100
    strong: float = 75.0
    good: float = 60.0
    fair: float = 45.0


DEFAULT_CONFIG = ScoringConfig()


def effective_credit(a: RequirementAssessment, cfg: ScoringConfig) -> float:
    if a.verdict == "MATCHED":
        return a.credit or 1.0
    if a.verdict == "PARTIAL":
        return a.credit or 0.5
    if a.verdict == "UNKNOWN":
        return cfg.unknown_credit
    return 0.0


def _weighted(assessments: list[RequirementAssessment], cfg: ScoringConfig) -> float | None:
    if not assessments:
        return None
    total = sum(1.0 if a.importance == "required" else cfg.preferred_weight for a in assessments)
    got = sum(
        (1.0 if a.importance == "required" else cfg.preferred_weight) * effective_credit(a, cfg)
        for a in assessments
    )
    return 100.0 * got / total


def skills_component(assessments: list[RequirementAssessment], cfg: ScoringConfig) -> ComponentScore:
    skills = [a for a in assessments if a.kind == "skill"]
    req = _weighted([a for a in skills if a.importance == "required"], cfg)
    pref = _weighted([a for a in skills if a.importance == "preferred"], cfg)
    w = cfg.weights["skills"]
    if req is None and pref is None:
        return ComponentScore(name="skills", score=None, weight=w, note="No skill requirements could be extracted.")
    if req is None:
        score, note = pref, "Only preferred skills were listed."
    elif pref is None:
        score, note = req, "Weighted credit across required skills."
    else:
        score = cfg.required_share * req + (1 - cfg.required_share) * pref
        note = f"{int(cfg.required_share * 100)}% required skills ({req:.0f}), rest preferred ({pref:.0f})."
    counts = {v: sum(a.verdict == v for a in skills) for v in ("MATCHED", "PARTIAL", "UNKNOWN", "MISSING")}
    note += (f" {counts['MATCHED']} matched, {counts['PARTIAL']} partial, "
             f"{counts['UNKNOWN']} unknown, {counts['MISSING']} missing.")
    return ComponentScore(name="skills", score=round(score, 2), weight=w, note=note)


def qualifications_component(assessments: list[RequirementAssessment], cfg: ScoringConfig) -> ComponentScore:
    quals = [a for a in assessments if a.kind == "qualification"]
    score = _weighted(quals, cfg)
    return ComponentScore(
        name="qualifications",
        score=None if score is None else round(score, 2),
        weight=cfg.weights["qualifications"],
        note="No qualifications listed." if score is None else f"{len(quals)} qualification(s) assessed.",
    )


def semantic_component(similarity: float | None, cfg: ScoringConfig) -> ComponentScore:
    w = cfg.weights["semantic"]
    if similarity is None:
        return ComponentScore(name="semantic", score=None, weight=w, note="Embeddings unavailable.")
    span = cfg.semantic_ceiling - cfg.semantic_floor
    score = max(0.0, min(100.0, 100.0 * (similarity - cfg.semantic_floor) / span))
    return ComponentScore(
        name="semantic", score=round(score, 2), weight=w,
        note=f"Cosine similarity {similarity:.2f} between role description and your profile.",
    )


def experience_component(
    cand: Candidate, req: ExtractedRequirements, job_min: float | None, job_max: float | None,
    cfg: ScoringConfig,
) -> ComponentScore:
    w = cfg.weights["experience"]
    need = req.min_experience_years if req.min_experience_years is not None else job_min
    cap = req.max_experience_years if req.max_experience_years is not None else job_max
    if need is None:
        return ComponentScore(name="experience", score=None, weight=w, note="Role states no experience requirement.")
    if cand.total_years is None:
        return ComponentScore(
            name="experience", score=round(cfg.unknown_credit * 100, 2), weight=w,
            note=f"Role wants {need:g}+ yrs; your years of experience aren't set (unknown, not a gap).",
        )
    have = cand.total_years
    if have >= need:
        over = cap is not None and have > cap + 3
        return ComponentScore(
            name="experience", score=85.0 if over else 100.0, weight=w,
            note=f"You have {have:g} yrs vs {need:g}+ required" + (" (may be over-qualified)." if over else "."),
        )
    score = 100.0 * (have / need) if need > 0 else 100.0
    return ComponentScore(
        name="experience", score=round(max(0.0, score), 2), weight=w,
        note=f"You have {have:g} yrs vs {need:g}+ required.",
    )


def location_component(cand: Candidate, job: dict, cfg: ScoringConfig) -> ComponentScore:
    w = cfg.weights["location"]
    mode = normalize_text(job.get("work_mode") or "")
    if "remote" in mode:
        return ComponentScore(name="location", score=100.0, weight=w, note="Remote role.")
    jcity, jstate = normalize_text(job.get("location_city") or ""), normalize_text(job.get("location_state") or "")
    if not jcity and not jstate:
        return ComponentScore(name="location", score=None, weight=w, note="Job location not stated.")
    prefs = [normalize_text(p) for p in cand.preferred_locations]
    ccity, cstate = normalize_text(cand.location_city or ""), normalize_text(cand.location_state or "")
    if not (ccity or cstate or prefs):
        return ComponentScore(
            name="location", score=round(cfg.unknown_credit * 100, 2), weight=w,
            note="Your location isn't set (unknown, not a gap).",
        )
    targets = {t for t in [ccity, *prefs] if t}
    if jcity and any(jcity == t or jcity in t or t in jcity for t in targets):
        return ComponentScore(name="location", score=100.0, weight=w, note=f"Matches your location/preferences ({job.get('location_city')}).")
    if jstate and (jstate == cstate or any(jstate in p for p in prefs)):
        return ComponentScore(name="location", score=70.0, weight=w, note="Same state, different city.")
    hybrid = "hybrid" in mode
    return ComponentScore(
        name="location", score=40.0 if hybrid else 25.0, weight=w,
        note="Outside your location and preferred locations" + (" (hybrid role)." if hybrid else "."),
    )


def combine(components: list[ComponentScore]) -> tuple[float, list[ComponentScore]]:
    live = [c for c in components if c.score is not None]
    total = sum(c.weight for c in live)
    for c in components:
        c.effective_weight = round(c.weight / total, 4) if (c.score is not None and total) else 0.0
    if not live or total == 0:
        return 0.0, components
    return round(sum(c.score * c.weight for c in live) / total, 2), components  # type: ignore[operator]


def label_for(score: float, cfg: ScoringConfig = DEFAULT_CONFIG) -> str:
    if score >= cfg.strong:
        return "strong"
    if score >= cfg.good:
        return "good"
    if score >= cfg.fair:
        return "fair"
    return "low"


def verification_confidence(assessments: list[RequirementAssessment], cfg: ScoringConfig) -> float:
    if not assessments:
        return 0.0
    weight = lambda a: 1.0 if a.importance == "required" else cfg.preferred_weight  # noqa: E731
    total = sum(weight(a) for a in assessments)
    known = sum(weight(a) for a in assessments if a.verdict != "UNKNOWN")
    return round(known / total, 2)
