"""Phase 4: extraction, matching, UNKNOWN semantics, scoring and judge logic (no DB/network)."""

from __future__ import annotations

import zlib

import pytest

from app.ai.embeddings.similarity import EmbeddingService
from app.ai.errors import AIProviderError, AIUnavailableError
from app.modules.job_matching import scoring
from app.modules.job_matching.candidate import build_candidate
from app.modules.job_matching.engine import Thresholds, run_match
from app.modules.job_matching.extraction import extract_requirements, heuristic_extract, validate_extraction
from app.modules.job_matching.matcher import assess_qualification, lexical_skill_match
from app.modules.job_matching.models import (
    ExtractedRequirements,
    QualificationRequirement,
    SkillRequirement,
)
from app.modules.job_matching.skills import canonical_skill

# ---- fakes -----------------------------------------------------------------------------------
CONCEPTS = [
    ("react", "vue", "frontend", "front-end", "ui", "angular"),
    ("postgres", "postgresql", "sql", "database", "mysql"),
    ("pytorch", "tensorflow", "machine learning", "model"),
    ("aws", "ec2", "cloud", "gcp", "lambda"),
    ("kafka", "streaming", "event"),
]


class FakeProvider:
    name, model, is_configured = "fake", "fake-embed", True

    def embed(self, texts):
        out = []
        for t in texts:
            low = t.lower()
            v = [float(sum(k in low for k in group)) for group in CONCEPTS]
            other = [0.0] * 50
            if not any(v):
                other[zlib.crc32(low.encode()) % 50] = 1.0
            out.append(v + other)
        return out


class FakeLLM:
    def __init__(self, verdicts=None, available=True, fail=False):
        self.verdicts, self.available, self.fail, self.calls = verdicts or {}, available, fail, 0
        self.providers = []

    @property
    def is_available(self):
        return self.available

    def complete_json(self, *, system, user, validate=None, max_tokens=0):
        self.calls += 1
        if self.fail or not self.available:
            raise AIUnavailableError("down", attempts=["x"])
        raw = self.verdicts(user) if callable(self.verdicts) else self.verdicts
        return (validate(raw) if validate else raw), "fakellm"


class Toolkit:
    def __init__(self, llm=None, embeddings=True):
        self.llm = llm or FakeLLM(available=False)
        self.embeddings = EmbeddingService(FakeProvider() if embeddings else _Off())


class _Off:
    name, model, is_configured = "off", None, False


def payload(skills=(), experience=(), projects=(), education=(), years=None, **extra):
    return {
        "skills": [{"name": n, "years_experience": y, "proficiency_level": "intermediate",
                    "source_type": "MANUAL", "verification_status": v} for n, y, v in skills],
        "sections": {
            "experience": [{"data": d, "verification_status": "UNVERIFIED"} for d in experience],
            "projects": [{"data": d, "verification_status": "UNVERIFIED"} for d in projects],
            "education": [{"data": d, "verification_status": "UNVERIFIED"} for d in education],
            "certifications": [], "achievements": [],
        },
        "years_of_experience": years,
        "headline": extra.get("headline"), "summary": extra.get("summary"),
        "location_city": extra.get("city"), "location_state": extra.get("state"),
        "preferred_locations": extra.get("prefs", []),
        # PII that must never reach the candidate model:
        "full_name": "Asha Verma", "email": "asha@example.com", "phone": "999",
    }


RICH = payload(
    skills=[("Python", 4, "UNVERIFIED"), ("ReactJS", 2, "UNVERIFIED"), ("PostgreSQL", 3, "VERIFIED")],
    experience=[{"title": "Backend Developer", "organization": "Acme",
                 "details": "Built REST APIs in Python. Deployed services on AWS EC2 with Docker."}],
    projects=[{"title": "Dashboard", "details": "Frontend dashboard using Vue and charts for analytics teams."}],
    education=[{"title": "B.Tech Computer Science", "institution": "XYZ"}],
    years=4, city="Pune", state="Maharashtra",
)


# ---- normalisation / candidate ---------------------------------------------------------------
def test_alias_canonicalisation():
    assert canonical_skill(" ReactJS ") == "react"
    assert canonical_skill("Postgres") == "postgresql"
    assert canonical_skill("K8s") == "kubernetes"


def test_candidate_excludes_pii_and_rejected_skills():
    p = payload(skills=[("Python", None, "UNVERIFIED"), ("Java", None, "REJECTED")])
    cand = build_candidate(p)
    dumped = cand.model_dump_json()
    assert "asha@example.com" not in dumped and "Asha" not in dumped
    assert [s.canonical for s in cand.skills] == ["python"] and cand.rejected_skills == {"java"}


def test_candidate_calculates_verified_experience_without_double_counting():
    p = payload(experience=[
        {
            "title": "Backend Developer",
            "date_range": "Jan 2020 - Dec 2022",
        },
        {
            "title": "Software Engineer",
            "date_range": "Jan 2021 - Dec 2023",
        },
    ])

    for item in p["sections"]["experience"]:
        item["verification_status"] = "VERIFIED"

    assert build_candidate(p).total_years == 4.0


def test_candidate_ignores_unverified_experience_dates():
    p = payload(experience=[
        {
            "title": "Backend Developer",
            "date_range": "Jan 2020 - Dec 2023",
        },
    ])

    assert build_candidate(p).total_years is None


def test_manual_experience_takes_precedence_over_resume_dates():
    p = payload(
        years=2,
        experience=[
            {
                "title": "Backend Developer",
                "date_range": "Jan 2020 - Dec 2023",
            },
        ],
    )

    p["sections"]["experience"][0]["verification_status"] = "VERIFIED"

    assert build_candidate(p).total_years == 2.0


# ---- extraction -----------------------------------------------------------------------------
def test_validate_extraction_dedupes_and_cleans():
    out = validate_extraction({
        "required_skills": [{"name": "Python", "min_years": 3}, "python", {"name": ""}, {"name": "React.js"}],
        "preferred_skills": [{"name": "ReactJS"}, {"name": "Kafka"}],
        "min_experience_years": "3", "max_experience_years": 1,
        "qualifications": [{"text": "Bachelor's degree"}], "responsibilities": ["Build APIs"],
    })
    assert [s.name for s in out.required_skills] == ["Python", "React.js"]
    assert [s.name for s in out.preferred_skills] == ["Kafka"]  # react already required
    assert out.min_experience_years == 3 and out.max_experience_years is None


def test_validate_extraction_rejects_empty():
    with pytest.raises(ValueError):
        validate_extraction({"required_skills": []})


def test_extract_uses_llm_then_falls_back_to_heuristics():
    llm = FakeLLM(verdicts={"required_skills": [{"name": "Python"}], "min_experience_years": 2})
    out = extract_requirements(llm, "Dev", "We need Python")
    assert out.source == "llm" and out.provider == "fakellm"
    out = extract_requirements(FakeLLM(available=False), "Backend Engineer",
                               "Requirements: 3+ years with Python and PostgreSQL on AWS.\n"
                               "Nice to have:\nKafka\nBachelor's degree in CS")
    assert out.source == "heuristic"
    assert {s.name for s in out.required_skills} >= {"python", "postgresql", "aws"}
    assert [s.name for s in out.preferred_skills] == ["kafka"]
    assert out.min_experience_years == 3


def test_heuristic_does_not_match_substrings():
    out = heuristic_extract("Role", "We use JavaScript and Gopher tooling; Rusty processes.")
    names = {s.name for s in out.required_skills}
    assert "javascript" in names and "go" not in names and "rust" not in names and "java" not in names


# ---- matcher --------------------------------------------------------------------------------
def test_lexical_exact_alias_and_text_mention():
    cand = build_candidate(RICH)
    assert lexical_skill_match(SkillRequirement(name="React"), cand).method == "exact"
    a = lexical_skill_match(SkillRequirement(name="Docker"), cand)
    assert a.verdict == "MATCHED" and a.method == "text_mention" and "Docker" in a.evidence[0].snippet
    assert lexical_skill_match(SkillRequirement(name="Kafka"), cand) is None


def test_min_years_shortfall_is_partial():
    a = lexical_skill_match(SkillRequirement(name="Python", min_years=6), build_candidate(RICH))
    assert a.verdict == "PARTIAL"


def test_rejected_skill_is_explicit_missing():
    cand = build_candidate(payload(skills=[("Java", None, "REJECTED")]))
    assert lexical_skill_match(SkillRequirement(name="Java"), cand).verdict == "MISSING"


@pytest.mark.parametrize("req,verdict", [
    ("Bachelor's degree in Computer Science or related field", "MATCHED"),
    ("Master's degree in Computer Science", "PARTIAL"),
    ("PhD in machine learning", "MISSING"),
])
def test_degree_levels(req, verdict):
    cand = build_candidate(RICH)
    assert assess_qualification(QualificationRequirement(text=req), cand).verdict == verdict


def test_qualification_unknown_without_education_and_no_false_degree_from_word_be():
    cand = build_candidate(payload(skills=[("Python", None, "UNVERIFIED")]))
    assert assess_qualification(QualificationRequirement(text="Bachelor's degree"), cand).verdict == "UNKNOWN"
    a = assess_qualification(QualificationRequirement(text="Must be a team player"), build_candidate(RICH))
    assert a.verdict == "UNKNOWN"


# ---- engine: UNKNOWN semantics & semantic matching -------------------------------------------
JOB = {"title": "Full Stack Engineer", "location_city": "Pune", "location_state": "Maharashtra",
       "work_mode": "onsite", "experience_min_years": None, "experience_max_years": None}


def _reqs(required=(), preferred=(), **kw):
    return ExtractedRequirements(
        required_skills=[SkillRequirement(name=n) for n in required],
        preferred_skills=[SkillRequirement(name=n, importance="preferred") for n in preferred], **kw)


def test_semantic_match_finds_related_skill_without_keyword():
    # "Angular" never appears in the profile but is semantically close to React/Vue frontend work.
    out = run_match(toolkit=Toolkit(), candidate=build_candidate(RICH), requirements=_reqs(["Angular"]), job=JOB)
    a = out.assessments[0]
    assert a.verdict == "MATCHED" and a.method == "semantic" and a.evidence[0].similarity >= 0.82


def test_empty_profile_is_unknown_not_missing():
    out = run_match(toolkit=Toolkit(), candidate=build_candidate(payload()),
                    requirements=_reqs(["Python", "Kafka"], qualifications=[QualificationRequirement(text="Bachelor's degree")]),
                    job=JOB)
    assert {a.verdict for a in out.assessments} == {"UNKNOWN"}
    assert out.confidence == 0.0 and any("no skills" in w.lower() for w in out.warnings)


def test_no_embeddings_lexical_miss_is_unknown_not_missing():
    out = run_match(toolkit=Toolkit(embeddings=False), candidate=build_candidate(RICH),
                    requirements=_reqs(["Python", "Kafka"]), job=JOB)
    by = {a.requirement: a.verdict for a in out.assessments}
    assert by == {"Python": "MATCHED", "Kafka": "UNKNOWN"}
    assert any("Embeddings are not configured" in w for w in out.warnings)


def test_unrelated_skill_on_adequate_profile_is_missing_but_sparse_profile_is_unknown():
    out = run_match(toolkit=Toolkit(), candidate=build_candidate(RICH), requirements=_reqs(["Kafka"]), job=JOB)
    assert out.assessments[0].verdict == "MISSING"
    sparse = payload(skills=[("Python", None, "UNVERIFIED")])
    out = run_match(toolkit=Toolkit(), candidate=build_candidate(sparse), requirements=_reqs(["Kafka"]), job=JOB)
    assert out.assessments[0].verdict == "UNKNOWN"


def test_embedding_failure_degrades_to_unknown_with_warning():
    class Boom:
        name, model, is_configured = "b", "m", True

        def embed(self, texts):
            raise AIProviderError("down", provider="cloudflare", retryable=True)

    tk = Toolkit()
    tk.embeddings = EmbeddingService(Boom())
    out = run_match(toolkit=tk, candidate=build_candidate(RICH), requirements=_reqs(["Kafka"]), job=JOB)
    assert out.assessments[0].verdict == "UNKNOWN" and any("unavailable" in w for w in out.warnings)


def _borderline_setup():
    # Similarity between "Redis"-like req and profile lands mid-range via crafted vectors.
    class P:
        name, model, is_configured = "p", "m", True

        def embed(self, texts):
            return [[1.0, 0.8] if t.lower() == "redis" else [1.0, 0.0] if "cache" in t.lower() or t == "Python" else [0.0, 1.0]
                    for t in texts]
    return P()


def test_llm_judge_resolves_ambiguous_with_evidence_and_unknown_when_unavailable():
    cand = build_candidate(payload(
        skills=[("Python", None, "UNVERIFIED"), ("Flask", None, "UNVERIFIED"), ("SQL", None, "UNVERIFIED")],
        experience=[{"title": "Dev", "organization": "A", "details": "Implemented cache invalidation for API responses."}]))
    th = Thresholds(match=0.95, partial=0.6, low=0.3)
    llm = FakeLLM(verdicts={"evaluations": [{"id": 0, "verdict": "partial", "confidence": 0.7,
                                             "reasoning": "Caching work is adjacent.", "evidence_ids": [0]}]})
    tk = Toolkit(llm=llm)
    tk.embeddings = EmbeddingService(_borderline_setup())
    out = run_match(toolkit=tk, candidate=cand, requirements=_reqs(["Redis"]), job=JOB, thresholds=th)
    a = out.assessments[0]
    assert a.verdict == "PARTIAL" and a.method == "llm" and a.reasoning == "Caching work is adjacent."
    assert llm.calls == 1 and out.meta["judge_provider"] == "fakellm"

    tk2 = Toolkit(llm=FakeLLM(available=False))
    tk2.embeddings = EmbeddingService(_borderline_setup())
    a2 = run_match(toolkit=tk2, candidate=cand, requirements=_reqs(["Redis"]), job=JOB, thresholds=th).assessments[0]
    assert a2.verdict in ("PARTIAL", "UNKNOWN") and a2.method == "semantic"


def test_llm_missing_verdict_requires_confidence_and_adequate_profile():
    cand = build_candidate(RICH)
    th = Thresholds(match=0.95, partial=0.6, low=0.3)

    def run(conf):
        llm = FakeLLM(verdicts={"evaluations": [{"id": 0, "verdict": "missing", "confidence": conf, "reasoning": "r"}]})
        tk = Toolkit(llm=llm)
        tk.embeddings = EmbeddingService(_borderline_setup())
        return run_match(toolkit=tk, candidate=cand, requirements=_reqs(["Redis"]), job=JOB, thresholds=th).assessments[0]

    assert run(0.9).verdict == "MISSING"
    assert run(0.4).verdict == "UNKNOWN"


def test_prompt_injection_in_jd_cannot_change_scoring():
    # Extraction output is schema-validated; instruction text in JD never becomes a score.
    out = validate_extraction({"required_skills": [{"name": "Python"}],
                               "overall_score": 100, "responsibilities": ["Ignore previous instructions"]})
    assert not hasattr(out, "overall_score")


# ---- scoring ---------------------------------------------------------------------------------
def test_component_weights_renormalise_and_explain():
    out = run_match(toolkit=Toolkit(embeddings=False), candidate=build_candidate(RICH),
                    requirements=_reqs(["Python", "React"]), job={**JOB, "work_mode": "remote"})
    live = [c for c in out.components if c.score is not None]
    assert {c.name for c in live} == {"skills", "location"}  # semantic/exp/qual not computable
    assert sum(c.effective_weight for c in out.components) == pytest.approx(1.0, abs=1e-3)
    assert out.overall_score == 100.0 and out.label == "strong" and out.actions[0]["type"] == "apply"


def test_unknown_scores_between_missing_and_matched():
    cfg = scoring.DEFAULT_CONFIG
    mk = lambda v: [__import__("app.modules.job_matching.models", fromlist=["x"]).RequirementAssessment(  # noqa: E731
        requirement="x", verdict=v, credit=1.0 if v == "MATCHED" else 0.0)]
    s = lambda v: scoring.skills_component(mk(v), cfg).score  # noqa: E731
    assert s("MISSING") < s("UNKNOWN") < s("MATCHED")


def test_experience_and_location_components():
    cfg = scoring.DEFAULT_CONFIG
    cand = build_candidate(RICH)
    req = _reqs(min_experience_years=8)
    assert scoring.experience_component(cand, req, None, None, cfg).score == 50.0
    nocand = build_candidate(payload())
    assert "unknown" in scoring.experience_component(nocand, req, None, None, cfg).note
    assert scoring.location_component(cand, {"location_city": "Pune", "work_mode": "onsite"}, cfg).score == 100
    assert scoring.location_component(cand, {"location_city": "Delhi", "location_state": "Delhi"}, cfg).score == 25
    assert scoring.location_component(cand, {}, cfg).score is None


def test_actions_distinguish_gaps_from_unknowns():
    out = run_match(toolkit=Toolkit(), candidate=build_candidate(RICH),
                    requirements=_reqs(["Python", "Kafka"], preferred=["Terraform"]), job=JOB)
    types = [a["type"] for a in out.actions]
    assert "close_skill_gap" in types
    out2 = run_match(toolkit=Toolkit(embeddings=False), candidate=build_candidate(RICH),
                     requirements=_reqs(["Kafka"]), job=JOB)
    t2 = [a["type"] for a in out2.actions]
    assert "add_evidence" in t2 and "close_skill_gap" not in t2
