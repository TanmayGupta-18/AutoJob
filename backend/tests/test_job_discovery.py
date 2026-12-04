"""Phase 3: job providers, normalization, dedup, JD reader, SSRF, expiration safety."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.database.session import get_db
from app.main import create_app
from app.modules.job_discovery.providers import (
    AdzunaProvider,
    GreenhouseProvider,
    LeverProvider,
    _parse_datetime,
)
from app.modules.job_discovery.service import (
    content_fingerprint_for,
    expire_missing,
    refresh_from_providers,
    upsert_job,
)
from app.modules.job_discovery.ssrf import UnsafeURLError, assert_public_http_url
from app.schemas.jobs import NormalizedJobDraft


@pytest.fixture()
def jobs_client(test_settings: Settings, db_session: Session, tmp_path: Path) -> TestClient:
    settings = test_settings.model_copy(
        update={
            "STORAGE_PATH": tmp_path,
            "APP_DEBUG": False,
            "ADZUNA_APP_ID": "test-id",
            "ADZUNA_APP_KEY": "test-key",
            "GREENHOUSE_BOARD_TOKENS": "acme",
            "LEVER_COMPANY_SITES": "acme",
            "GREENHOUSE_COMPANY_NAMES": "acme=Acme Corporation",
            "LEVER_COMPANY_NAMES": "acme=Acme Labs",
        }
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def _draft(source: str, ext_id: str, title: str, company: str, desc: str, **kw) -> NormalizedJobDraft:
    return NormalizedJobDraft(
        source=source,
        external_job_id=ext_id,
        title=title,
        company_name=company,
        description_text=desc,
        **kw,
    )


def test_adzuna_provider_normalizes_snippet(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "111",
                        "title": "Backend Engineer",
                        "company": {"display_name": "Acme India"},
                        "location": {"area": ["India", "Karnataka", "Bengaluru"]},
                        "description": "Build APIs with FastAPI. Python required.",
                        "redirect_url": "https://example.com/jobs/111",
                        "created": "2026-01-15T10:00:00Z",
                        "salary_min": 1500000,
                        "salary_max": 2500000,
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    settings = test_settings.model_copy(
        update={"ADZUNA_APP_ID": "id", "ADZUNA_APP_KEY": "key", "ADZUNA_COUNTRY": "in"}
    )
    drafts = AdzunaProvider(settings, client=client).search(
        query="python", location="Bengaluru", page=1, results_per_page=10
    )
    assert len(drafts) == 1
    assert drafts[0].company_name == "Acme India"
    assert drafts[0].location_city == "Bengaluru"


def test_greenhouse_uses_registry_not_token(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 9,
                        "title": "Platform Engineer",
                        "location": {"name": "Hyderabad, India"},
                        "content": "<p>Own reliability.</p>",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/9",
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    settings = test_settings.model_copy(
        update={
            "GREENHOUSE_BOARD_TOKENS": "acme",
            "GREENHOUSE_COMPANY_NAMES": "acme=Acme Corporation",
        }
    )
    drafts = GreenhouseProvider(settings, client=client).search(
        query=None, location=None, page=1, results_per_page=10
    )
    assert drafts[0].company_name == "Acme Corporation"
    assert drafts[0].company_name_is_heuristic is False


def test_greenhouse_heuristic_without_registry(test_settings: Settings) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 1,
                        "title": "Eng",
                        "location": {"name": "India"},
                        "content": "Work",
                        "absolute_url": "https://boards.greenhouse.io/unknownco/jobs/1",
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    settings = test_settings.model_copy(
        update={"GREENHOUSE_BOARD_TOKENS": "unknownco", "GREENHOUSE_COMPANY_NAMES": ""}
    )
    drafts = GreenhouseProvider(settings, client=client).search(
        query=None, location=None, page=1, results_per_page=5
    )
    assert "unknownco" in drafts[0].company_name
    assert drafts[0].company_name_is_heuristic is True
    assert drafts[0].company_name != "unknownco"  # not raw token alone as verified name


def test_lever_registry_and_ms_timestamp(test_settings: Settings) -> None:
    ms = 1_700_000_000_000  # ms epoch

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {
                    "id": "lev-1",
                    "text": "Data Engineer",
                    "categories": {"location": "Pune", "commitment": "full-time"},
                    "descriptionPlain": "SQL and pipelines.",
                    "hostedUrl": "https://jobs.lever.co/acme/lev-1",
                    "createdAt": ms,
                }
            ],
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    settings = test_settings.model_copy(
        update={"LEVER_COMPANY_SITES": "acme", "LEVER_COMPANY_NAMES": "acme=Acme Labs"}
    )
    drafts = LeverProvider(settings, client=client).search(
        query=None, location=None, page=1, results_per_page=10
    )
    assert drafts[0].company_name == "Acme Labs"
    assert drafts[0].posted_at is not None
    assert drafts[0].posted_at.year == 2023


def test_parse_datetime_ms() -> None:
    dt = _parse_datetime(1_700_000_000_000)
    assert dt is not None
    assert dt.tzinfo is not None
    assert _parse_datetime("2026-01-15T10:00:00Z") is not None


def test_upsert_dedup_same_source(db_session: Session) -> None:
    draft = _draft("adzuna", "x1", "SRE", "Co", "Keep systems up")
    job1, created1 = upsert_job(db_session, draft)
    job2, created2 = upsert_job(db_session, draft)
    assert created1 is True and created2 is False
    assert job1.id == job2.id


def test_cross_source_fingerprint_keeps_separate_rows(db_session: Session) -> None:
    desc = "Identical full description text for matching fingerprint"
    a = _draft("adzuna", "a1", "Backend", "SameCo", desc, apply_url="https://adzuna.example/a1")
    g = _draft(
        "greenhouse",
        "board:9",
        "Backend",
        "SameCo",
        desc,
        apply_url="https://boards.greenhouse.io/x/9",
    )
    job_a, _ = upsert_job(db_session, a)
    job_g, _ = upsert_job(db_session, g)
    assert job_a.id != job_g.id
    assert job_a.apply_url != job_g.apply_url
    assert "greenhouse" in (job_a.also_seen_sources or [])
    assert "adzuna" in (job_g.also_seen_sources or [])
    # Non-identical should not link
    other = _draft("lever", "l1", "Backend", "SameCo", "Totally different body text here")
    job_o, _ = upsert_job(db_session, other)
    assert job_o.also_seen_sources == [] or "adzuna" not in job_o.also_seen_sources


def test_filtered_search_does_not_expire(db_session: Session, test_settings: Settings) -> None:
    """Keyword-filtered refresh must never expire other jobs from the same source."""
    keep = _draft("greenhouse", "acme:keep-1", "Keep Me", "Co", "Stable role")
    gone = _draft("greenhouse", "acme:gone-1", "Maybe Gone", "Co", "Other role")
    upsert_job(db_session, keep)
    upsert_job(db_session, gone)
    db_session.flush()

    # Simulate filtered search that only returns keep-1
    def fake_search(settings, **kwargs):
        return [keep], ["greenhouse"], [], [], []  # no successful board results

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    svc.search_providers = fake_search  # type: ignore[assignment]
    try:
        upserted, expired, *_ = refresh_from_providers(
            db_session,
            test_settings,
            query="Keep",
            location=None,
            sources=["greenhouse"],
            results_per_page=20,
            complete_refresh=False,
        )
        assert expired == 0
        # even with complete_refresh=True, empty board_results must not expire
        _, expired2, *_ = refresh_from_providers(
            db_session,
            test_settings,
            query="Keep",
            location=None,
            sources=["greenhouse"],
            results_per_page=20,
            complete_refresh=True,
        )
        assert expired2 == 0
    finally:
        svc.search_providers = original  # type: ignore[assignment]

    from app.models.job import Job
    from sqlalchemy import select

    rows = list(db_session.scalars(select(Job).where(Job.source == "greenhouse")).all())
    assert all(r.is_active for r in rows)


def test_empty_results_do_not_expire(db_session: Session, test_settings: Settings) -> None:
    upsert_job(db_session, _draft("lever", "l1", "Role", "Co", "Desc"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers

    def empty_search(settings, **kwargs):
        # Pretend complete but empty — still must not expire
        return [], ["lever"], [], [], []

    svc.search_providers = empty_search  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session,
            test_settings,
            query=None,
            location=None,
            sources=["lever"],
            results_per_page=20,
            complete_refresh=True,
        )
        assert expired == 0
    finally:
        svc.search_providers = original  # type: ignore[assignment]


def test_complete_refresh_can_expire(db_session: Session, test_settings: Settings) -> None:
    from app.modules.job_discovery.providers import BoardFetchResult

    upsert_job(db_session, _draft("greenhouse", "acme:keep-1", "Keep", "Co", "A"))
    upsert_job(db_session, _draft("greenhouse", "acme:drop-1", "Drop", "Co", "B"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    kept = _draft("greenhouse", "acme:keep-1", "Keep", "Co", "A")
    board = BoardFetchResult(
        provider="greenhouse",
        board_key="acme",
        success=True,
        empty=False,
        drafts=[kept],
    )

    def complete_search(settings, **kwargs):
        return [kept], ["greenhouse"], [], [], [board]

    svc.search_providers = complete_search  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session,
            test_settings,
            query=None,
            location=None,
            sources=["greenhouse"],
            results_per_page=50,
            complete_refresh=True,
        )
        assert expired == 1
    finally:
        svc.search_providers = original  # type: ignore[assignment]

    from app.models.job import Job
    from sqlalchemy import select

    dropped = db_session.scalar(select(Job).where(Job.external_job_id == "acme:drop-1"))
    assert dropped is not None and dropped.is_active is False


def test_ssrf_rejects_private_and_decimal_ips() -> None:
    with pytest.raises(UnsafeURLError):
        assert_public_http_url("http://127.0.0.1/admin")
    with pytest.raises(UnsafeURLError):
        assert_public_http_url("http://169.254.169.254/latest/meta-data")
    with pytest.raises(UnsafeURLError):
        assert_public_http_url("http://2130706433/")
    with pytest.raises(UnsafeURLError):
        assert_public_http_url("ftp://example.com/file")


def test_import_text_and_list_sort(jobs_client: TestClient) -> None:
    text = (
        "Job Title: Senior Python Developer\n"
        "Company: Example Labs\n"
        "Location: Chennai\n\n"
        "We need a Senior Python Developer to build data products with FastAPI and Postgres."
    )
    response = jobs_client.post("/api/v1/jobs/import/text", json={"text": text})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["role_title"] == "Senior Python Developer"
    assert body["company_name"] == "Example Labs"
    job_id = body["job"]["id"]

    listed = jobs_client.get("/api/v1/jobs", params={"q": "Python", "sort": "title"})
    assert listed.status_code == 200
    data = listed.json()
    assert data["total"] >= 1
    assert any(item["id"] == job_id for item in data["items"])

    detail = jobs_client.get(f"/api/v1/jobs/{job_id}")
    assert detail.status_code == 200
    assert "FastAPI" in detail.json()["description_text"]


def test_import_pdf(jobs_client: TestClient) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        "Role: QA Engineer\nCompany: Quality Co\nWrite test plans for web apps.",
        fontsize=11,
    )
    content = document.tobytes()
    document.close()
    response = jobs_client.post(
        "/api/v1/jobs/import/pdf",
        files={"file": ("jd.pdf", content, "application/pdf")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert "QA Engineer" in (body.get("role_title") or body["description_text"])


def test_search_with_mock_provider(jobs_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    draft = _draft(
        "adzuna",
        "mock-1",
        "Frontend Engineer",
        "UI Corp",
        "React and TypeScript",
        location_city="Mumbai",
    )

    def fake_search(settings, **kwargs):
        return [draft], ["adzuna"], ["greenhouse", "lever"], [], []

    monkeypatch.setattr(
        "app.modules.job_discovery.service.search_providers",
        fake_search,
    )
    response = jobs_client.post(
        "/api/v1/jobs/search",
        json={"query": "Frontend", "location": "Mumbai", "persist": True},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["persisted"] == 1
    assert body["items"][0]["title"] == "Frontend Engineer"


def test_import_url_ssrf_blocked(jobs_client: TestClient) -> None:
    response = jobs_client.post(
        "/api/v1/jobs/import/url",
        json={"url": "http://127.0.0.1/secret"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unsafe_url"


def test_refresh_endpoint_defaults_no_expire(
    jobs_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_refresh(db, settings, **kwargs):
        assert kwargs.get("complete_refresh") is False
        return 0, 0, [], ["adzuna"], []

    monkeypatch.setattr(
        "app.modules.job_discovery.service.refresh_from_providers",
        fake_refresh,
    )
    response = jobs_client.post("/api/v1/jobs/refresh", json={"query": "python"})
    assert response.status_code == 200
    assert response.json()["expired"] == 0


def test_one_board_404_does_not_expire_other_board(db_session: Session, test_settings: Settings) -> None:
    """Board A succeeds; board B 404s — B's jobs must remain active."""
    from app.modules.job_discovery.providers import BoardFetchResult

    upsert_job(db_session, _draft("greenhouse", "boardA:1", "A1", "Co", "desc A1"))
    upsert_job(db_session, _draft("greenhouse", "boardB:1", "B1", "Co", "desc B1"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    kept = _draft("greenhouse", "boardA:1", "A1", "Co", "desc A1")
    results = [
        BoardFetchResult(
            provider="greenhouse", board_key="boardA", success=True, empty=False, drafts=[kept]
        ),
        BoardFetchResult(
            provider="greenhouse", board_key="boardB", success=False, empty=True, error="http_404"
        ),
    ]

    def fake(settings, **kwargs):
        return [kept], ["greenhouse"], [], [{"source": "greenhouse", "board": "boardB", "error": "http_404"}], results

    svc.search_providers = fake  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session, test_settings, query=None, location=None,
            sources=["greenhouse"], results_per_page=50, complete_refresh=True,
        )
        assert expired == 0
    finally:
        svc.search_providers = original  # type: ignore[assignment]

    from app.models.job import Job
    from sqlalchemy import select

    b = db_session.scalar(select(Job).where(Job.external_job_id == "boardB:1"))
    assert b is not None and b.is_active is True


def test_one_board_500_does_not_expire(db_session: Session, test_settings: Settings) -> None:
    from app.modules.job_discovery.providers import BoardFetchResult

    upsert_job(db_session, _draft("lever", "siteA:1", "A", "Co", "d"))
    upsert_job(db_session, _draft("lever", "siteB:9", "B", "Co", "d2"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    kept = _draft("lever", "siteA:1", "A", "Co", "d")
    results = [
        BoardFetchResult(provider="lever", board_key="siteA", success=True, empty=False, drafts=[kept]),
        BoardFetchResult(provider="lever", board_key="siteB", success=False, empty=True, error="http_500"),
    ]

    def fake(settings, **kwargs):
        return [kept], ["lever"], [], [], results

    svc.search_providers = fake  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session, test_settings, query=None, location=None,
            sources=["lever"], results_per_page=50, complete_refresh=True,
        )
        assert expired == 0
    finally:
        svc.search_providers = original  # type: ignore[assignment]


def test_one_board_empty_does_not_expire(db_session: Session, test_settings: Settings) -> None:
    from app.modules.job_discovery.providers import BoardFetchResult

    upsert_job(db_session, _draft("greenhouse", "emptyboard:1", "X", "Co", "d"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    results = [
        BoardFetchResult(
            provider="greenhouse", board_key="emptyboard", success=True, empty=True, drafts=[]
        ),
    ]

    def fake(settings, **kwargs):
        return [], ["greenhouse"], [], [], results

    svc.search_providers = fake  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session, test_settings, query=None, location=None,
            sources=["greenhouse"], results_per_page=50, complete_refresh=True,
        )
        assert expired == 0
    finally:
        svc.search_providers = original  # type: ignore[assignment]


def test_multiple_boards_succeed_expire_only_missing_on_each(
    db_session: Session, test_settings: Settings
) -> None:
    from app.modules.job_discovery.providers import BoardFetchResult

    upsert_job(db_session, _draft("greenhouse", "a:1", "A1", "Co", "d1"))
    upsert_job(db_session, _draft("greenhouse", "a:old", "Aold", "Co", "d2"))
    upsert_job(db_session, _draft("greenhouse", "b:1", "B1", "Co", "d3"))
    upsert_job(db_session, _draft("greenhouse", "b:old", "Bold", "Co", "d4"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    a1 = _draft("greenhouse", "a:1", "A1", "Co", "d1")
    b1 = _draft("greenhouse", "b:1", "B1", "Co", "d3")
    results = [
        BoardFetchResult(provider="greenhouse", board_key="a", success=True, empty=False, drafts=[a1]),
        BoardFetchResult(provider="greenhouse", board_key="b", success=True, empty=False, drafts=[b1]),
    ]

    def fake(settings, **kwargs):
        return [a1, b1], ["greenhouse"], [], [], results

    svc.search_providers = fake  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session, test_settings, query=None, location=None,
            sources=["greenhouse"], results_per_page=50, complete_refresh=True,
        )
        assert expired == 2
    finally:
        svc.search_providers = original  # type: ignore[assignment]

    from app.models.job import Job
    from sqlalchemy import select

    assert db_session.scalar(select(Job).where(Job.external_job_id == "a:old")).is_active is False
    assert db_session.scalar(select(Job).where(Job.external_job_id == "b:old")).is_active is False
    assert db_session.scalar(select(Job).where(Job.external_job_id == "a:1")).is_active is True


def test_filtered_search_never_expires_even_with_complete_flag(
    db_session: Session, test_settings: Settings
) -> None:
    """Keyword filter path yields no board_results → zero expirations."""
    upsert_job(db_session, _draft("greenhouse", "acme:1", "Role", "Co", "desc"))
    db_session.flush()

    import app.modules.job_discovery.service as svc

    original = svc.search_providers
    draft = _draft("greenhouse", "acme:1", "Role", "Co", "desc")

    def filtered(settings, **kwargs):
        # Simulate keyword search: drafts returned, but no board_results
        return [draft], ["greenhouse"], [], [], []

    svc.search_providers = filtered  # type: ignore[assignment]
    try:
        _, expired, *_ = refresh_from_providers(
            db_session, test_settings, query="Role", location=None,
            sources=["greenhouse"], results_per_page=20, complete_refresh=True,
        )
        assert expired == 0
    finally:
        svc.search_providers = original  # type: ignore[assignment]


def test_pinned_http_rejects_private_before_connect(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pinning path must refuse private IPs and never connect to them."""
    from app.modules.job_discovery import pinned_http

    connected_to: list[tuple] = []

    def fake_create_connection(address, timeout=None):
        connected_to.append(address)
        raise AssertionError("must not connect to private IP")

    monkeypatch.setattr(pinned_http.socket, "create_connection", fake_create_connection)

    with pytest.raises(Exception):
        pinned_http.pinned_request("http://127.0.0.1/secret", timeout=1, max_bytes=1000)

    assert connected_to == []


def test_pinned_http_connects_only_to_validated_ip(monkeypatch: pytest.MonkeyPatch) -> None:
    """After public resolution, TCP connect target must be the pinned public IP."""
    from app.modules.job_discovery import pinned_http
    import io

    connected_to: list[tuple] = []

    class FakeSock:
        def close(self):
            return None

        def sendall(self, data):
            self.sent = data

        def recv(self, n):
            return b""

        def makefile(self, *a, **k):
            # Minimal HTTP/1.1 response
            raw = (
                b"HTTP/1.1 200 OK\r\nContent-Length: 40\r\n"
                b"Content-Type: text/plain\r\n\r\n"
                b"Job Title: Pinned Role\nCompany: Pin Co\n"
            )
            return io.BytesIO(raw)

    def fake_resolve(hostname, port=None):
        assert hostname == "example.com"
        return ["93.184.216.34"]

    def fake_create_connection(address, timeout=None):
        connected_to.append(address)
        assert address[0] == "93.184.216.34"
        return FakeSock()

    monkeypatch.setattr(pinned_http, "resolve_public_addresses", fake_resolve)
    monkeypatch.setattr(pinned_http.socket, "create_connection", fake_create_connection)

    # HTTP (no TLS) path
    # http.client will use our sock
    class FakeHTTPResponse:
        def __init__(self):
            self.status = 200
            self._body = b"Job Title: Pinned Role\nCompany: Pin Co\nExtra text here ok"

        def getheaders(self):
            return [("Content-Type", "text/plain"), ("Content-Length", str(len(self._body)))]

        def read(self, n=-1):
            data = self._body
            self._body = b""
            return data

    class FakeConn:
        def __init__(self, *a, **k):
            self.sock = None

        def request(self, *a, **k):
            return None

        def getresponse(self):
            return FakeHTTPResponse()

        def close(self):
            return None

    monkeypatch.setattr(pinned_http.http.client, "HTTPConnection", FakeConn)

    result = pinned_http.pinned_request(
        "http://example.com/jd",
        timeout=2,
        max_bytes=10_000,
        max_redirects=2,
    )
    assert result.pinned_ip == "93.184.216.34"
    assert connected_to == [("93.184.216.34", 80)]
    assert result.status_code == 200


def test_pinned_redirect_revalidates(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.job_discovery import pinned_http
    from app.modules.job_discovery.ssrf import UnsafeURLError

    calls: list[str] = []

    def fake_resolve(hostname, port=None):
        calls.append(hostname)
        if hostname == "evil.local":
            raise UnsafeURLError("private", details={"host": hostname})
        return ["93.184.216.34"]

    hop = {"n": 0}

    class FakeHTTPResponse:
        def __init__(self, status, headers, body=b""):
            self.status = status
            self._headers = headers
            self._body = body

        def getheaders(self):
            return list(self._headers.items())

        def read(self, n=-1):
            data = self._body
            self._body = b""
            return data

    class FakeConn:
        def __init__(self, *a, **k):
            self.sock = None

        def request(self, *a, **k):
            return None

        def getresponse(self):
            hop["n"] += 1
            if hop["n"] == 1:
                return FakeHTTPResponse(302, {"location": "http://evil.local/steal"})
            return FakeHTTPResponse(200, {"content-type": "text/plain"}, b"ok text content for jd here")

        def close(self):
            return None

    monkeypatch.setattr(pinned_http, "resolve_public_addresses", fake_resolve)
    monkeypatch.setattr(pinned_http.socket, "create_connection", lambda *a, **k: type("S", (), {"close": lambda self: None})())
    monkeypatch.setattr(pinned_http.http.client, "HTTPConnection", FakeConn)

    with pytest.raises(UnsafeURLError):
        pinned_http.pinned_request("http://example.com/start", timeout=2, max_bytes=1000, max_redirects=3)
