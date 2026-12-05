"""Phase 4 integration tests: matching APIs, persistence on existing tables, provider fallback.

All AI providers are faked; no network access. Requires the PostgreSQL test database like the
other integration tests (``docker compose exec -T backend python -m pytest -q``).
"""

from __future__ import annotations

import zlib

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings.similarity import EmbeddingService
from app.ai.errors import AIProviderError
from app.ai.orchestrator.factory import AIToolkit, build_ai_toolkit
from app.ai.orchestrator.router import LLMRouter
from app.ai.providers.llm import GroqProvider, OpenRouterProvider
from app.api.deps import get_ai_toolkit
from app.models import Job, JobMatch, JobRequirement, Skill, SkillGapAnalysis, UserProfile, UserSkill

CONCEPTS = [("react", "vue", "frontend"), ("postgres", "sql", "database"), ("aws", "cloud", "ec2"),
            ("kafka", "streaming"), ("terraform", "infrastructure")]


class FakeEmbeddings:
    name, model, is_configured = "fake", "fake-embed", True

    def embed(self, texts):
        out = []
        for t in texts:
            low = t.lower()
            v = [float(sum(k in low for k in g)) for g in CONCEPTS]
            other = [0.0] * 50  # unrecognised text gets its own near-orthogonal direction
            if not any(v):
                other[zlib.crc32(low.encode()) % 50] = 1.0
            out.append(v + other)
        return out


class FakeLLMProvider:
    """Answers extraction prompts by job title; judge prompts get an empty (invalid) answer."""

    def __init__(self, name="fake-llm", configured=True):
        self.name, self._configured, self.extraction_calls = name, configured, 0

    @property
    def is_configured(self):
        return self._configured

    def complete_json(self, *, system, user, max_tokens=0, temperature=0.0):
        if "<job_description>" not in user:
            return {"evaluations": []}
        self.extraction_calls += 1
        if "Boom" in user:
            raise RuntimeError("unexpected bug in extraction")
        if "Frontend" in user:
            return {"required_skills": [{"name": "React"}, {"name": "TypeScript"}], "min_experience_years": 1}
        return {
            "required_skills": [{"name": "Python"}, {"name": "Kafka"}],
            "preferred_skills": [{"name": "Terraform"}],
            "min_experience_years": 3,
            "qualifications": [{"text": "Bachelor's degree in Computer Science"}],
            "responsibilities": ["Build backend APIs"],
        }


def make_toolkit(provider=None) -> tuple[AIToolkit, FakeLLMProvider]:
    provider = provider or FakeLLMProvider()
    return AIToolkit(llm=LLMRouter([provider]), embeddings=EmbeddingService(FakeEmbeddings())), provider


@pytest.fixture()
def toolkit(client: TestClient):
    tk, provider = make_toolkit()
    client.app.dependency_overrides[get_ai_toolkit] = lambda: tk
    return tk, provider


def add_profile(db: Session, skills=("Python", "PostgreSQL", "React")) -> UserProfile:
    profile = UserProfile(full_name="Test User", email="t@example.com", years_of_experience=4,
                          location_city="Pune", location_state="Maharashtra")
    db.add(profile)
    db.flush()
    for name in skills:
        skill = Skill(name=name, normalized_name=name.casefold())
        db.add(skill)
        db.flush()
        db.add(UserSkill(user_profile_id=profile.id, skill_id=skill.id, proficiency_level="intermediate",
                         source_type="MANUAL", verification_status="UNVERIFIED"))
    db.flush()
    return profile


def add_job(db: Session, title="Backend Engineer", ext="j1", **kw) -> Job:
    job = Job(source="test", external_job_id=ext, title=title, company_name="Acme",
              description_text=f"{title}. Requirements: Python, Kafka. Nice to have Terraform.",
              location_city="Pune", location_state="Maharashtra", work_mode="onsite", **kw)
    db.add(job)
    db.flush()
    return job


def count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


# ---- tests ----------------------------------------------------------------------------------
def test_profile_required_and_unknown_job(client, db_session, toolkit):
    job = add_job(db_session)
    r = client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "profile_required"
    add_profile(db_session)
    r = client.post("/api/v1/matching/jobs/00000000-0000-0000-0000-000000000001/evaluate", json={})
    assert r.status_code == 404
    assert client.get(f"/api/v1/matching/jobs/{job.id}").status_code == 404  # not evaluated yet


def test_evaluate_persists_on_existing_tables_and_is_idempotent(client, db_session, toolkit):
    tk, provider = toolkit
    profile, job = add_profile(db_session), None
    job = add_job(db_session)
    jobs_before = count(db_session, Job)

    r = client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    assert r.status_code == 200, r.text
    body = r.json()
    by = {a["requirement"]: a for a in body["assessments"]}
    assert 0 <= body["overall_score"] <= 100
    assert by["Python"]["verdict"] == "MATCHED"
    assert by["Kafka"]["verdict"] in ("MISSING", "UNKNOWN")
    assert by["Bachelor's degree in Computer Science"]["verdict"] == "UNKNOWN"  # no education recorded
    assert {c["name"] for c in body["components"]} >= {"skills", "semantic", "experience", "location"}
    assert body["actions"] and body["counts"]["matched"] >= 1

    assert count(db_session, JobMatch, JobMatch.job_id == job.id) == 1
    assert count(db_session, SkillGapAnalysis, SkillGapAnalysis.target_job_id == job.id) == 1
    req_rows = count(db_session, JobRequirement, JobRequirement.job_id == job.id)
    assert req_rows >= 6
    assert db_session.scalar(select(Skill).where(Skill.normalized_name == "kafka")) is not None
    match = db_session.scalar(select(JobMatch).where(JobMatch.job_id == job.id))
    assert match.skill_score is not None and match.explanation["assessments"]

    # idempotent: cached (no new LLM call), forced (recompute) – never duplicates
    calls = provider.extraction_calls
    client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={"force": True})
    assert provider.extraction_calls == calls  # requirements cached by description hash
    assert count(db_session, JobMatch, JobMatch.job_id == job.id) == 1
    assert count(db_session, SkillGapAnalysis, SkillGapAnalysis.target_job_id == job.id) == 1
    assert count(db_session, JobRequirement, JobRequirement.job_id == job.id) == req_rows
    assert count(db_session, Job) == jobs_before and db_session.get(Job, job.id).title == "Backend Engineer"
    assert profile.id is not None


def test_changed_job_description_triggers_reextraction_without_duplicates(client, db_session, toolkit):
    _tk, provider = toolkit
    add_profile(db_session)
    job = add_job(db_session)
    client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    rows = count(db_session, JobRequirement, JobRequirement.job_id == job.id)
    job.description_text += " Also needs AWS."
    db_session.flush()
    client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    assert provider.extraction_calls == 2
    assert count(db_session, JobRequirement, JobRequirement.job_id == job.id) == rows


def test_empty_profile_reports_unknown_not_gaps(client, db_session, toolkit):
    add_profile(db_session, skills=())
    job = add_job(db_session)
    body = client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={}).json()
    assert {a["verdict"] for a in body["assessments"]} == {"UNKNOWN"}
    gap = db_session.scalar(select(SkillGapAnalysis).where(SkillGapAnalysis.target_job_id == job.id))
    assert gap.missing_skills == []
    assert any(a["type"] == "add_evidence" for a in body["actions"])
    assert body["warnings"]


def test_recommendations_ranked_filtered_and_staleness(client, db_session, toolkit):
    profile = add_profile(db_session)
    strong = add_job(db_session, title="Frontend Engineer", ext="fe")  # React matched, TypeScript unknown/missing
    weak = add_job(db_session, title="Backend Engineer", ext="be")
    r = client.post("/api/v1/matching/evaluate", json={"limit": 5})
    assert r.status_code == 200 and r.json()["evaluated"] == 2 and r.json()["remaining"] == 0

    recs = client.get("/api/v1/matching/recommendations").json()
    scores = [i["overall_score"] for i in recs["items"]]
    assert recs["total"] == 2 and scores == sorted(scores, reverse=True)
    assert recs["items"][0]["job"]["id"] == str(strong.id) and recs["items"][0]["is_stale"] is False
    assert recs["profile"]["exists"] is True

    cutoff = (scores[0] + scores[1]) / 2
    filtered = client.get("/api/v1/matching/recommendations", params={"min_score": cutoff}).json()
    assert filtered["total"] == 1 and filtered["items"][0]["job"]["id"] == str(strong.id)

    # profile edit → stored matches flagged stale
    skill = Skill(name="Kafka", normalized_name="kafka-x")
    db_session.add(skill)
    db_session.flush()
    db_session.add(UserSkill(user_profile_id=profile.id, skill_id=skill.id, proficiency_level="expert",
                             source_type="MANUAL", verification_status="UNVERIFIED"))
    db_session.flush()
    stale = client.get("/api/v1/matching/recommendations").json()
    assert all(i["is_stale"] for i in stale["items"])
    assert weak.id is not None


def test_batch_pagination_and_per_job_failure_isolation(client, db_session, toolkit):
    add_profile(db_session)
    add_job(db_session, title="Backend A", ext="a")
    add_job(db_session, title="Backend B", ext="b")
    add_job(db_session, title="Boom Engineer", ext="c")  # extraction raises an unexpected bug
    first = client.post("/api/v1/matching/evaluate", json={"limit": 2}).json()
    assert first["evaluated"] + len(first["failed"]) == 2 and first["remaining"] >= 1
    rest = client.post("/api/v1/matching/evaluate", json={"limit": 5}).json()
    total_ok = first["evaluated"] + rest["evaluated"]
    failed = first["failed"] + rest["failed"]
    assert total_ok == 2 and len(failed) >= 1 and "Boom" not in str(failed)  # no internals leaked
    assert count(db_session, JobMatch) == 2  # failed job rolled back cleanly


def test_user_driven_match_status_is_preserved_on_reevaluation(client, db_session, toolkit):
    add_profile(db_session)
    job = add_job(db_session)
    client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    match = db_session.scalar(select(JobMatch).where(JobMatch.job_id == job.id))
    match.match_status = "saved"
    db_session.flush()
    client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={"force": True})
    assert db_session.scalar(select(JobMatch.match_status).where(JobMatch.job_id == job.id)) == "saved"


def test_groq_rate_limit_falls_back_to_openrouter_end_to_end(client, db_session):
    def groq(_r):
        return httpx.Response(429)

    extraction = ('{"required_skills":[{"name":"Python"}],"min_experience_years":2,'
                  '"responsibilities":["APIs"]}')

    def router_handler(_r):
        return httpx.Response(200, json={"choices": [{"message": {"content": extraction}}]})

    mk = lambda cls, h: cls(api_key="k", model="m", base_url="https://x/v1", max_retries=1,  # noqa: E731
                            client=httpx.Client(transport=httpx.MockTransport(h)), sleep=lambda _s: None)
    tk = AIToolkit(llm=LLMRouter([mk(GroqProvider, groq), mk(OpenRouterProvider, router_handler)]),
                   embeddings=EmbeddingService(FakeEmbeddings()))
    client.app.dependency_overrides[get_ai_toolkit] = lambda: tk
    add_profile(db_session)
    job = add_job(db_session)
    body = client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={}).json()
    assert body["meta"]["extraction_provider"] == "openrouter" and body["meta"]["extraction_source"] == "llm"


def test_all_ai_down_degrades_to_heuristics_and_keyword_matching(client, db_session):
    class DownEmbeddings:
        name, model, is_configured = "down", "m", True

        def embed(self, texts):
            raise AIProviderError("down", provider="cloudflare", retryable=True)

    tk = AIToolkit(llm=LLMRouter([FakeLLMProvider(configured=False)]), embeddings=EmbeddingService(DownEmbeddings()))
    client.app.dependency_overrides[get_ai_toolkit] = lambda: tk
    add_profile(db_session)
    job = add_job(db_session)
    r = client.post(f"/api/v1/matching/jobs/{job.id}/evaluate", json={})
    assert r.status_code == 200
    body = r.json()
    assert body["meta"]["extraction_source"] == "heuristic"
    assert any("unavailable" in w for w in body["warnings"])
    assert {a["requirement"]: a["verdict"] for a in body["assessments"]}["python"] == "MATCHED"


def test_status_exposes_booleans_only_never_secrets(client, db_session, test_settings):
    secret = "sk-live-super-secret"
    settings = test_settings.model_copy(update={"GROQ_API_KEY": SecretStr(secret), "OPENROUTER_API_KEY": None,
                                                "CLOUDFLARE_ACCOUNT_ID": "acct", "CLOUDFLARE_API_TOKEN": SecretStr(secret)})
    tk = build_ai_toolkit(settings)
    client.app.dependency_overrides[get_ai_toolkit] = lambda: tk
    r = client.get("/api/v1/matching/status")
    assert r.status_code == 200
    ai = r.json()["ai"]
    assert ai["groq_configured"] is True and ai["openrouter_configured"] is False
    assert ai["embeddings_configured"] is True and ai["llm_available"] is True
    assert secret not in r.text and secret not in repr(settings) and secret not in repr(tk.llm.providers)
