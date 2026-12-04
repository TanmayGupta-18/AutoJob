"""Modular job source adapters: Adzuna, Greenhouse, Lever."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings
from app.schemas.jobs import NormalizedJobDraft

logger = logging.getLogger(__name__)


class BoardFetchResult:
    """Outcome of fetching a single Greenhouse board or Lever site.

    Expiration may only use results where success is True, empty is False,
    and the caller requested a complete refresh. 404 / 5xx / empty are never
    grounds to expire that board's existing jobs.
    """

    __slots__ = ("provider", "board_key", "success", "empty", "drafts", "error")

    def __init__(
        self,
        *,
        provider: str,
        board_key: str,
        success: bool,
        empty: bool,
        drafts: list[NormalizedJobDraft] | None = None,
        error: str | None = None,
    ) -> None:
        self.provider = provider
        self.board_key = board_key
        self.success = success
        self.empty = empty
        self.drafts = drafts or []
        self.error = error

    @property
    def seen_external_ids(self) -> set[str]:
        return {d.external_job_id for d in self.drafts}


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        # Lever uses millisecond epoch; values > 1e12 are treated as ms
        ts = float(value)
        if ts > 1_000_000_000_000:
            ts = ts / 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return _parse_datetime(int(text))
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _guess_work_mode(text: str | None) -> str | None:
    if not text:
        return None
    lowered = text.lower()
    if "remote" in lowered:
        return "remote"
    if "hybrid" in lowered:
        return "hybrid"
    if "on-site" in lowered or "onsite" in lowered or "office" in lowered:
        return "onsite"
    return None


class JobProvider(ABC):
    name: str

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self.settings = settings
        self._client = client
        self._owns_client = client is None

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                timeout=self.settings.JOB_HTTP_TIMEOUT_SECONDS,
                follow_redirects=True,
                headers={"User-Agent": "AI-Job-Assistant/0.1 (Phase3 marketplace)"},
            )
            self._owns_client = True
        return self._client

    def close(self) -> None:
        if self._owns_client and self._client is not None:
            self._client.close()
            self._client = None

    @abstractmethod
    def is_configured(self) -> bool:
        ...

    @abstractmethod
    def search(
        self,
        *,
        query: str | None,
        location: str | None,
        page: int,
        results_per_page: int,
    ) -> list[NormalizedJobDraft]:
        ...


class AdzunaProvider(JobProvider):
    """Adzuna Jobs API — India-first via ADZUNA_COUNTRY (default 'in').

    Notes:
    - Requires ADZUNA_APP_ID and ADZUNA_APP_KEY.
    - Results often contain short snippets rather than full JD text; we store
      what the API returns and do not invent fuller descriptions.
    """

    name = "adzuna"

    def is_configured(self) -> bool:
        return bool(self.settings.ADZUNA_APP_ID and self.settings.ADZUNA_APP_KEY)

    def search(
        self,
        *,
        query: str | None,
        location: str | None,
        page: int,
        results_per_page: int,
    ) -> list[NormalizedJobDraft]:
        if not self.is_configured():
            return []
        country = (self.settings.ADZUNA_COUNTRY or "in").strip().lower()
        url = f"https://api.adzuna.com/v1/api/jobs/{quote(country)}/search/{page}"
        params = {
            "app_id": self.settings.ADZUNA_APP_ID,
            "app_key": self.settings.ADZUNA_APP_KEY,
            "results_per_page": results_per_page,
            "content-type": "application/json",
        }
        if query:
            params["what"] = query
        if location:
            params["where"] = location
        response = self._http().get(url, params=params)
        response.raise_for_status()
        payload = response.json()
        results = payload.get("results") or []
        drafts: list[NormalizedJobDraft] = []
        for item in results:
            draft = self._normalize(item)
            if draft is not None:
                drafts.append(draft)
        return drafts

    def _normalize(self, item: dict[str, Any]) -> NormalizedJobDraft | None:
        external_id = str(item.get("id") or "").strip()
        title = (item.get("title") or "").strip()
        company = ((item.get("company") or {}).get("display_name") or "").strip()
        if not external_id or not title or not company:
            return None
        location_obj = item.get("location") or {}
        area = location_obj.get("area") or []
        city = None
        state = None
        if isinstance(area, list) and area:
            # Adzuna area is typically [country, state, city, ...]
            if len(area) >= 3:
                state = str(area[1]) if area[1] else None
                city = str(area[-1]) if area[-1] else None
            elif len(area) == 2:
                city = str(area[-1]) if area[-1] else None
        description = (item.get("description") or "").strip() or title
        salary_min = item.get("salary_min")
        salary_max = item.get("salary_max")
        salary_min_inr = int(salary_min) if isinstance(salary_min, (int, float)) else None
        salary_max_inr = int(salary_max) if isinstance(salary_max, (int, float)) else None
        salary_raw = None
        if salary_min_inr or salary_max_inr:
            salary_raw = f"{salary_min_inr or '?'} - {salary_max_inr or '?'} INR"
        return NormalizedJobDraft(
            source=self.name,
            external_job_id=external_id,
            title=title[:300],
            company_name=company[:255],
            location_city=(city or None),
            location_state=(state or None),
            country="India" if (self.settings.ADZUNA_COUNTRY or "in").lower() == "in" else "Unknown",
            work_mode=_guess_work_mode(description),
            employment_type=(item.get("contract_type") or item.get("contract_time") or None),
            salary_min_inr=salary_min_inr,
            salary_max_inr=salary_max_inr,
            salary_currency="INR",
            salary_raw=salary_raw,
            description_text=description,
            apply_url=(item.get("redirect_url") or None),
            posted_at=_parse_datetime(item.get("created")),
            raw_payload=item,
        )


class GreenhouseProvider(JobProvider):
    """Greenhouse public Job Board API (no auth for public boards)."""

    name = "greenhouse"

    def is_configured(self) -> bool:
        return bool(self.settings.greenhouse_board_token_list)

    def search(
        self,
        *,
        query: str | None,
        location: str | None,
        page: int,
        results_per_page: int,
    ) -> list[NormalizedJobDraft]:
        if not self.is_configured():
            return []
        drafts: list[NormalizedJobDraft] = []
        q = (query or "").strip().lower()
        loc = (location or "").strip().lower()
        for token in self.settings.greenhouse_board_token_list:
            url = f"https://boards-api.greenhouse.io/v1/boards/{quote(token)}/jobs"
            response = self._http().get(url, params={"content": "true"})
            if response.status_code == 404:
                logger.warning("Greenhouse board not found: %s", token)
                continue
            response.raise_for_status()
            payload = response.json()
            jobs = payload.get("jobs") or []
            for item in jobs:
                draft = self._normalize(item, board_token=token)
                if draft is None:
                    continue
                hay = f"{draft.title} {draft.company_name} {draft.description_text}".lower()
                if q and q not in hay:
                    continue
                if loc:
                    loc_hay = f"{draft.location_city or ''} {draft.location_state or ''} {draft.country}".lower()
                    if loc not in loc_hay and loc not in hay:
                        continue
                drafts.append(draft)
                if len(drafts) >= results_per_page * page:
                    break
        # Simple client-side pagination after filter
        start = max(0, (page - 1) * results_per_page)
        end = start + results_per_page
        return drafts[start:end]

    def _normalize(self, item: dict[str, Any], *, board_token: str) -> NormalizedJobDraft | None:
        external_id = str(item.get("id") or "").strip()
        title = (item.get("title") or "").strip()
        if not external_id or not title:
            return None
        location_name = (item.get("location") or {}).get("name") or ""
        city = location_name.split(",")[0].strip() if location_name else None
        registry = self.settings.greenhouse_company_name_map
        registered = registry.get(board_token)
        company_name_is_heuristic = False
        if registered:
            company = registered
        else:
            # Never treat board token / internal id as a verified company name
            raw = item.get("company_name")
            if isinstance(raw, str) and raw.strip() and raw.strip() != board_token:
                company = raw.strip()
            else:
                company = f"Greenhouse board ({board_token})"
                company_name_is_heuristic = True
        # Prefer absolute content if present
        content = item.get("content") or item.get("absolute_url") or ""
        if isinstance(content, str) and content.startswith("<"):
            # Strip simple HTML tags without adding a dependency
            import re

            description = re.sub(r"<[^>]+>", " ", content)
            description = re.sub(r"\s+", " ", description).strip()
        else:
            description = str(content or title).strip()
        apply_url = item.get("absolute_url") or None
        return NormalizedJobDraft(
            source=self.name,
            external_job_id=f"{board_token}:{external_id}",
            title=title[:300],
            company_name=str(company)[:255],
            location_city=city[:120] if city else None,
            country="India",
            work_mode=_guess_work_mode(f"{location_name} {description}"),
            description_text=description or title,
            apply_url=apply_url,
            posted_at=_parse_datetime(item.get("updated_at") or item.get("created_at")),
            raw_payload={**item, "_board_token": board_token},
            company_name_is_heuristic=company_name_is_heuristic,
        )



    def fetch_complete_boards(self) -> list[BoardFetchResult]:
        """Per-board unfiltered dumps. Each board is reported independently."""
        results: list[BoardFetchResult] = []
        if not self.is_configured():
            return results
        for token in self.settings.greenhouse_board_token_list:
            url = f"https://boards-api.greenhouse.io/v1/boards/{quote(token)}/jobs"
            try:
                response = self._http().get(url, params={"content": "true"})
            except Exception as exc:  # noqa: BLE001
                logger.warning("Greenhouse board %s request failed: %s", token, exc)
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=token,
                        success=False,
                        empty=True,
                        error=str(exc),
                    )
                )
                continue
            if response.status_code == 404:
                logger.warning("Greenhouse board not found: %s", token)
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=token,
                        success=False,
                        empty=True,
                        error="http_404",
                    )
                )
                continue
            if response.status_code >= 400:
                logger.warning(
                    "Greenhouse board %s returned HTTP %s", token, response.status_code
                )
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=token,
                        success=False,
                        empty=True,
                        error=f"http_{response.status_code}",
                    )
                )
                continue
            try:
                payload = response.json()
                jobs = payload.get("jobs") or []
                drafts: list[NormalizedJobDraft] = []
                for item in jobs:
                    draft = self._normalize(item, board_token=token)
                    if draft is not None:
                        drafts.append(draft)
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=token,
                        success=True,
                        empty=len(drafts) == 0,
                        drafts=drafts,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=token,
                        success=False,
                        empty=True,
                        error=str(exc),
                    )
                )
        return results

class LeverProvider(JobProvider):
    """Lever public postings API."""

    name = "lever"

    def is_configured(self) -> bool:
        return bool(self.settings.lever_company_site_list)

    def search(
        self,
        *,
        query: str | None,
        location: str | None,
        page: int,
        results_per_page: int,
    ) -> list[NormalizedJobDraft]:
        if not self.is_configured():
            return []
        drafts: list[NormalizedJobDraft] = []
        q = (query or "").strip().lower()
        loc = (location or "").strip().lower()
        for site in self.settings.lever_company_site_list:
            url = f"https://api.lever.co/v0/postings/{quote(site)}"
            response = self._http().get(url, params={"mode": "json"})
            if response.status_code == 404:
                logger.warning("Lever site not found: %s", site)
                continue
            response.raise_for_status()
            jobs = response.json()
            if not isinstance(jobs, list):
                continue
            for item in jobs:
                draft = self._normalize(item, site=site)
                if draft is None:
                    continue
                hay = f"{draft.title} {draft.company_name} {draft.description_text}".lower()
                if q and q not in hay:
                    continue
                if loc:
                    loc_hay = f"{draft.location_city or ''} {draft.country}".lower()
                    if loc not in loc_hay and loc not in hay:
                        continue
                drafts.append(draft)
                if len(drafts) >= results_per_page * page:
                    break
        start = max(0, (page - 1) * results_per_page)
        end = start + results_per_page
        return drafts[start:end]

    def _normalize(self, item: dict[str, Any], *, site: str) -> NormalizedJobDraft | None:
        external_id = str(item.get("id") or item.get("uniqueIdentifier") or "").strip()
        title = (item.get("text") or item.get("title") or "").strip()
        if not external_id or not title:
            return None
        categories = item.get("categories") or {}
        location_name = categories.get("location") or item.get("workplaceType") or ""
        city = str(location_name).split(",")[0].strip() if location_name else None
        description_parts = []
        for key in ("descriptionPlain", "description", "additionalPlain", "additional"):
            val = item.get(key)
            if val:
                description_parts.append(str(val))
        description = "\n\n".join(description_parts).strip() or title
        apply_url = item.get("hostedUrl") or item.get("applyUrl") or None
        commitment = categories.get("commitment")
        registry = self.settings.lever_company_name_map
        registered = registry.get(site)
        company_name_is_heuristic = False
        if registered:
            company = registered
        else:
            company = f"Lever site ({site})"
            company_name_is_heuristic = True
        return NormalizedJobDraft(
            source=self.name,
            external_job_id=f"{site}:{external_id}",
            title=title[:300],
            company_name=str(company)[:255],
            location_city=city[:120] if city else None,
            country="India",
            work_mode=_guess_work_mode(f"{location_name} {description}"),
            employment_type=str(commitment) if commitment else None,
            description_text=description,
            apply_url=apply_url,
            posted_at=_parse_datetime(item.get("createdAt")),
            raw_payload={**item, "_site": site},
            company_name_is_heuristic=company_name_is_heuristic,
        )



    def fetch_complete_boards(self) -> list[BoardFetchResult]:
        """Per-site unfiltered dumps. Each Lever site is reported independently."""
        results: list[BoardFetchResult] = []
        if not self.is_configured():
            return results
        for site in self.settings.lever_company_site_list:
            url = f"https://api.lever.co/v0/postings/{quote(site)}"
            try:
                response = self._http().get(url, params={"mode": "json"})
            except Exception as exc:  # noqa: BLE001
                logger.warning("Lever site %s request failed: %s", site, exc)
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=site,
                        success=False,
                        empty=True,
                        error=str(exc),
                    )
                )
                continue
            if response.status_code == 404:
                logger.warning("Lever site not found: %s", site)
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=site,
                        success=False,
                        empty=True,
                        error="http_404",
                    )
                )
                continue
            if response.status_code >= 400:
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=site,
                        success=False,
                        empty=True,
                        error=f"http_{response.status_code}",
                    )
                )
                continue
            try:
                jobs = response.json()
                if not isinstance(jobs, list):
                    results.append(
                        BoardFetchResult(
                            provider=self.name,
                            board_key=site,
                            success=False,
                            empty=True,
                            error="invalid_payload",
                        )
                    )
                    continue
                drafts = []
                for item in jobs:
                    draft = self._normalize(item, site=site)
                    if draft is not None:
                        drafts.append(draft)
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=site,
                        success=True,
                        empty=len(drafts) == 0,
                        drafts=drafts,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                results.append(
                    BoardFetchResult(
                        provider=self.name,
                        board_key=site,
                        success=False,
                        empty=True,
                        error=str(exc),
                    )
                )
        return results

def build_providers(
    settings: Settings, client: httpx.Client | None = None
) -> list[JobProvider]:
    return [
        AdzunaProvider(settings, client=client),
        GreenhouseProvider(settings, client=client),
        LeverProvider(settings, client=client),
    ]
