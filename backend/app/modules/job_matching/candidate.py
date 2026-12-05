"""Build a PII-minimised candidate evidence model from the existing profile payload.

Input is the dict produced by ``app.modules.profile.service.profile_payload``. Name, email,
phone, links and compensation are deliberately never copied, so nothing identifying can be
sent to an external provider.
"""

from __future__ import annotations

import re
from typing import Any

from datetime import date

from app.modules.job_matching.models import Candidate, CandidateSkill, EvidenceUnit
from app.modules.job_matching.skills import canonical_skill

_SECTION_KIND = {
    "experience": "experience",
    "projects": "project",
    "education": "education",
    "certifications": "certification",
}
_TITLE_KEYS = ("title", "role", "position", "degree", "name", "certification", "institution")
_SKIP_KEYS = {"source_excerpt", "email", "phone", "url", "link"}
MAX_UNIT_CHARS = 320


_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "may": 5, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_DATE_TOKEN = re.compile(
    r"\b(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|"
    r"may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+"
    r"(?P<month_year>(?:19|20)\d{2})\b"
    r"|\b(?P<year>(?:19|20)\d{2})\b"
    r"|\b(?P<present>present|current|now)\b",
    re.IGNORECASE,
)


def _date_range_months(value: str) -> tuple[int, int] | None:
    """Convert a recognizable employment date range into inclusive month indexes."""
    matches = list(_DATE_TOKEN.finditer(value))

    if len(matches) != 2:
        return None

    today = date.today()
    parsed: list[int] = []

    for index, match in enumerate(matches):
        if match.group("present"):
            year, month = today.year, today.month
        elif match.group("month_year"):
            year = int(match.group("month_year"))
            month = _MONTHS[match.group("month")[:3].lower()]
        else:
            year = int(match.group("year"))
            month = 1 if index == 0 else 12

        parsed.append(year * 12 + month - 1)

    start, end = parsed

    if start > end:
        return None

    return start, end


def _calculate_verified_experience(sections: dict[str, Any]) -> float | None:
    """Calculate total experience from verified employment, excluding overlaps."""
    intervals: list[tuple[int, int]] = []

    for item in sections.get("experience") or []:
        if str(item.get("verification_status", "")).upper() != "VERIFIED":
            continue

        data = item.get("data") or {}
        date_range = data.get("date_range")

        if not isinstance(date_range, str):
            continue

        interval = _date_range_months(date_range)

        if interval:
            intervals.append(interval)

    if not intervals:
        return None

    intervals.sort()
    merged: list[list[int]] = []

    for start, end in intervals:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])

    total_months = sum(end - start + 1 for start, end in merged)

    return round(total_months / 12, 1)


def _chunks(text: str) -> list[str]:
    parts = [p.strip(" -•*\t") for p in re.split(r"[\n\r]+|(?<=[.;])\s+", text) if p.strip(" -•*\t")]
    merged: list[str] = []
    for part in parts:
        if merged and len(merged[-1]) < 60:
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    return [m[:MAX_UNIT_CHARS] for m in merged]


def build_candidate(payload: dict[str, Any], *, max_units: int = 40) -> Candidate:
    skills: list[CandidateSkill] = []
    rejected: set[str] = set()
    seen: set[str] = set()
    for row in payload.get("skills") or []:
        canon = canonical_skill(row.get("name") or "")
        if not canon:
            continue
        if row.get("verification_status") == "REJECTED":
            rejected.add(canon)
            continue
        if canon in seen:
            continue
        seen.add(canon)
        skills.append(
            CandidateSkill(
                name=row["name"],
                canonical=canon,
                years=row.get("years_experience"),
                proficiency=row.get("proficiency_level"),
                source_type=row.get("source_type", "MANUAL"),
                verification_status=row.get("verification_status", "UNVERIFIED"),
            )
        )
    rejected -= seen

    units: list[EvidenceUnit] = []
    sections = payload.get("sections") or {}
    for section, kind in _SECTION_KIND.items():
        for idx, item in enumerate(sections.get(section) or []):
            if item.get("verification_status") == "REJECTED":
                continue
            data = item.get("data") or {}
            label = next((str(data[k]) for k in _TITLE_KEYS if data.get(k)), section.title())[:120]
            org = data.get("organization") or data.get("institution") or ""
            body = " ".join(
                str(v) for k, v in data.items() if v and k not in _SKIP_KEYS and isinstance(v, (str, int, float))
            )
            if kind in ("education", "certification"):
                units.append(EvidenceUnit(id=f"{kind}:{idx}", kind=kind, label=label, text=body[:MAX_UNIT_CHARS * 2]))
                continue
            header = f"{label} at {org}" if org and org not in label else label
            for j, chunk in enumerate(_chunks(body) or [label]):
                units.append(EvidenceUnit(id=f"{kind}:{idx}:{j}", kind=kind, label=header[:140], text=chunk))
    narrative = " ".join(filter(None, [payload.get("headline"), payload.get("summary")]))
    for j, chunk in enumerate(_chunks(narrative)[:4]):
        units.append(EvidenceUnit(id=f"summary:{j}", kind="summary", label="Profile summary", text=chunk))

    # Keep education/cert units always; trim narrative units if too many.
    keep = [u for u in units if u.kind in ("education", "certification")]
    rest = [u for u in units if u.kind not in ("education", "certification")]
    units = keep + rest[: max(0, max_units - len(keep))]

    years = payload.get("years_of_experience")

    if years is None:
        years = _calculate_verified_experience(payload.get("sections") or {})
    return Candidate(
        skills=skills,
        rejected_skills=rejected,
        units=units,
        total_years=float(years) if years is not None else None,
        headline=payload.get("headline"),
        summary=payload.get("summary"),
        location_city=payload.get("location_city"),
        location_state=payload.get("location_state"),
        preferred_locations=[str(x) for x in (payload.get("preferred_locations") or [])],
    )


def candidate_semantic_text(candidate: Candidate, limit: int = 1800) -> str:
    parts = [candidate.headline or "", candidate.summary or ""]
    parts.append("Skills: " + ", ".join(s.name for s in candidate.skills))
    parts += [f"{u.label}: {u.text}" for u in candidate.units if u.kind in ("experience", "project")]
    return " | ".join(p for p in parts if p)[:limit]
