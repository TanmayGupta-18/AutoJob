"""Matching pipeline: lexical → embeddings → LLM judge → explainable score. No DB access."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.ai.embeddings.similarity import cosine
from app.ai.errors import AIProviderError
from app.modules.job_matching import scoring
from app.modules.job_matching.actions import build_actions, build_summary
from app.modules.job_matching.candidate import candidate_semantic_text
from app.modules.job_matching.judge import JudgeItem, judge_ambiguous
from app.modules.job_matching.matcher import (
    EvidenceVector,
    assess_qualification,
    lexical_skill_match,
    top_semantic_evidence,
)
from app.modules.job_matching.models import (
    Candidate,
    Evidence,
    ExtractedRequirements,
    MatchOutcome,
    RequirementAssessment,
    SkillRequirement,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Thresholds:
    match: float = 0.82
    partial: float = 0.68
    low: float = 0.50
    max_judge_items: int = 12


def _job_text(job: dict[str, Any], req: ExtractedRequirements, limit: int = 1800) -> str:
    parts = [job.get("title") or "", ", ".join(s.name for s in req.required_skills),
             "; ".join(req.responsibilities)]
    return " | ".join(p for p in parts if p)[:limit]


def run_match(
    *,
    toolkit,
    candidate: Candidate,
    requirements: ExtractedRequirements,
    job: dict[str, Any],
    thresholds: Thresholds = Thresholds(),
    cfg: scoring.ScoringConfig = scoring.DEFAULT_CONFIG,
) -> MatchOutcome:
    warnings: list[str] = []
    meta: dict[str, Any] = {
        "extraction_source": requirements.source,
        "extraction_provider": requirements.provider,
        "embedding_model": toolkit.embeddings.model if toolkit.embeddings.is_configured else None,
        "judge_provider": None,
        "semantic_used": False,
    }
    if candidate.is_empty:
        warnings.append("Your profile has no skills or experience yet, so most requirements are unverifiable.")
    if requirements.source == "heuristic":
        warnings.append("AI extraction was unavailable; requirements were extracted with basic rules.")

    # 1. lexical pass
    assessments: list[RequirementAssessment] = []
    unresolved: list[SkillRequirement] = []
    resolved_by_name: dict[str, RequirementAssessment] = {}
    for req in requirements.all_skills:
        hit = lexical_skill_match(req, candidate)
        if hit:
            resolved_by_name[req.canonical] = hit
        else:
            unresolved.append(req)

    # 2. semantic pass (embeddings) for unresolved skills + whole-profile similarity
    pool: list[EvidenceVector] = []
    req_vecs: dict[str, list[float]] = {}
    overall_sim: float | None = None
    job_text = _job_text(job, requirements)
    cand_text = "" if candidate.is_empty else candidate_semantic_text(candidate)
    if toolkit.embeddings.is_configured and (unresolved or (job_text and cand_text)):
        evidence_items = [("skill", s.name, s.name) for s in candidate.skills] + [
            (u.kind, u.label, u.text) for u in candidate.units
        ]
        texts = [r.name for r in unresolved] + [t for _s, _l, t in evidence_items]
        extra = [job_text, cand_text] if (job_text and cand_text) else []
        try:
            vectors = toolkit.embeddings.embed(texts + extra)
            n_req = len(unresolved)
            for r, v in zip(unresolved, vectors[:n_req]):
                req_vecs[r.canonical] = v
            for (src, label, text), v in zip(evidence_items, vectors[n_req : n_req + len(evidence_items)]):
                pool.append(EvidenceVector(src, label, text, v))
            if extra:
                overall_sim = cosine(vectors[-2], vectors[-1])
            meta["semantic_used"] = True
        except AIProviderError as exc:
            warnings.append("Semantic matching was unavailable; unmatched skills are reported as unknown.")
            logger.warning("Embedding request failed", extra={"provider": exc.provider})
    elif unresolved:
        warnings.append("Embeddings are not configured; only exact/keyword matches were used.")

    ambiguous: list[tuple[SkillRequirement, list[Evidence]]] = []
    adequate = candidate.has_adequate_coverage
    for req in unresolved:
        vec = req_vecs.get(req.canonical)
        base = dict(requirement=req.name, kind="skill", importance=req.importance)
        if vec is None or not pool:
            resolved_by_name[req.canonical] = RequirementAssessment(
                **base, verdict="UNKNOWN", method="none",
                reasoning="No explicit evidence in your profile; not counted as a gap.",
            )
            continue
        top = top_semantic_evidence(vec, pool)
        best = top[0].similarity or 0.0
        if best >= thresholds.match:
            resolved_by_name[req.canonical] = RequirementAssessment(
                **base, verdict="MATCHED", credit=0.8, method="semantic", confidence=round(best, 2),
                evidence=top, reasoning=f"Closely related evidence in your profile (similarity {best:.2f}).",
            )
        elif best < thresholds.low:
            if adequate:
                resolved_by_name[req.canonical] = RequirementAssessment(
                    **base, verdict="MISSING", method="semantic", confidence=0.5, evidence=top[:1],
                    reasoning="Nothing in your skills, projects or experience relates to this.",
                )
            else:
                resolved_by_name[req.canonical] = RequirementAssessment(
                    **base, verdict="UNKNOWN", method="semantic", evidence=top[:1],
                    reasoning="No related evidence, but your profile is too sparse to call this a gap.",
                )
        else:
            ambiguous.append((req, top))

    # 3. LLM judge for ambiguous matches (highest-similarity first, capped)
    ambiguous.sort(key=lambda t: t[1][0].similarity or 0, reverse=True)
    judged_set, rest = ambiguous[: thresholds.max_judge_items], ambiguous[thresholds.max_judge_items :]
    verdicts: dict[int, Any] = {}
    if judged_set and toolkit.llm.is_available:
        items = [JudgeItem(i, r.name, r.importance, ev) for i, (r, ev) in enumerate(judged_set)]
        verdicts, meta["judge_provider"] = judge_ambiguous(toolkit.llm, job.get("title") or "", items)
        if not verdicts:
            warnings.append("AI evaluation of borderline skills was unavailable; used similarity only.")
    for i, (req, top) in enumerate(judged_set + rest):
        base = dict(requirement=req.name, kind="skill", importance=req.importance)
        best = top[0].similarity or 0.0
        v = verdicts.get(i) if i < len(judged_set) else None
        if v is not None:
            cited = [top[j] for j in v.evidence_ids if 0 <= j < len(top)] or top[:2]
            if v.verdict == "match":
                a = RequirementAssessment(**base, verdict="MATCHED", credit=round(0.8 + 0.2 * v.confidence, 2),
                                          method="llm", confidence=v.confidence, evidence=cited, reasoning=v.reasoning)
            elif v.verdict == "partial":
                a = RequirementAssessment(**base, verdict="PARTIAL", credit=round(0.3 + 0.4 * v.confidence, 2),
                                          method="llm", confidence=v.confidence, evidence=cited, reasoning=v.reasoning)
            elif v.verdict == "missing" and v.confidence >= 0.6 and adequate:
                a = RequirementAssessment(**base, verdict="MISSING", method="llm", confidence=v.confidence,
                                          evidence=cited, reasoning=v.reasoning)
            else:
                a = RequirementAssessment(**base, verdict="UNKNOWN", method="llm", confidence=v.confidence,
                                          evidence=cited, reasoning=v.reasoning or "Evidence is inconclusive.")
        elif best >= thresholds.partial:
            a = RequirementAssessment(**base, verdict="PARTIAL", credit=0.5, method="semantic",
                                      confidence=round(best, 2), evidence=top,
                                      reasoning=f"Related but unconfirmed evidence (similarity {best:.2f}).")
        else:
            a = RequirementAssessment(**base, verdict="UNKNOWN", method="semantic", confidence=round(best, 2),
                                      evidence=top[:2], reasoning="Only weakly related evidence; cannot confirm.")
        resolved_by_name[req.canonical] = a

    for req in requirements.all_skills:  # keep job order
        assessments.append(resolved_by_name[req.canonical])
    assessments += [assess_qualification(q, candidate) for q in requirements.qualifications]

    # 4. score
    for a in assessments:
        a.credit = round(scoring.effective_credit(a, cfg), 2)
    components = [
        scoring.skills_component(assessments, cfg),
        scoring.semantic_component(overall_sim, cfg),
        scoring.experience_component(candidate, requirements, job.get("experience_min_years"),
                                     job.get("experience_max_years"), cfg),
        scoring.qualifications_component(assessments, cfg),
        scoring.location_component(candidate, job, cfg),
    ]
    overall, components = scoring.combine(components)
    confidence = scoring.verification_confidence(assessments, cfg)
    label = scoring.label_for(overall, cfg)
    if not assessments:
        warnings.append("No requirements could be extracted from this job description.")
    return MatchOutcome(
        overall_score=overall, label=label, confidence=confidence, components=components,
        assessments=assessments, actions=build_actions(assessments, components),
        summary=build_summary(label, overall, assessments, confidence), warnings=warnings, meta=meta,
    )
