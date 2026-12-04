"""JD Reader: extract company, role, and full text from URL, PDF, or pasted text."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
import pymupdf

from app.core.config import Settings
from app.core.exceptions import AppError
from app.modules.job_discovery.ssrf import UnsafeURLError, assert_public_http_url, resolve_public_addresses

logger = logging.getLogger(__name__)


class JDExtractionError(AppError):
    def __init__(self, message: str, *, details: object = None) -> None:
        super().__init__(
            message,
            status_code=422,
            code="jd_extraction_failed",
            details=details,
        )


_TITLE_HINTS = re.compile(
    r"(?i)\b(job\s*title|position|role|opening)\s*[:\-]\s*(.+)"
)
_COMPANY_HINTS = re.compile(
    r"(?i)\b(company|organization|employer|about\s+us)\s*[:\-]\s*(.+)"
)
_HTML_TAG = re.compile(r"<[^>]+>")
_SCRIPT_STYLE = re.compile(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>")
_WHITESPACE = re.compile(r"\s+")


def _strip_html(text: str) -> str:
    cleaned = _SCRIPT_STYLE.sub(" ", text)
    cleaned = _HTML_TAG.sub(" ", cleaned)
    return _WHITESPACE.sub(" ", cleaned).strip()


def _first_nonempty_line(text: str) -> str | None:
    for line in text.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned
    return None


def extract_fields_from_text(text: str) -> dict[str, Any]:
    """Best-effort extraction of company and role from free text. Never invents."""
    notes: list[str] = []
    role_title: str | None = None
    company_name: str | None = None
    title_is_heuristic = False
    company_is_heuristic = False

    for match in _TITLE_HINTS.finditer(text):
        candidate = match.group(2).strip()
        if candidate and len(candidate) < 200:
            role_title = candidate
            notes.append("role_title inferred from labeled line")
            break

    for match in _COMPANY_HINTS.finditer(text):
        candidate = match.group(2).strip()
        if candidate and len(candidate) < 200:
            company_name = candidate.split(".")[0].strip()
            notes.append("company_name inferred from labeled line")
            break

    if role_title is None:
        first = _first_nonempty_line(text)
        if first and len(first) < 120:
            role_title = first
            title_is_heuristic = True
            notes.append("role_title taken from first line (heuristic)")

    return {
        "company_name": company_name,
        "role_title": role_title,
        "description_text": text.strip(),
        "extraction_notes": notes,
        "company_name_is_heuristic": company_is_heuristic,
        "title_is_heuristic": title_is_heuristic,
    }


def extract_from_pasted_text(text: str, *, source_label: str = "pasted_text") -> dict[str, Any]:
    cleaned = (text or "").strip()
    if len(cleaned) < 20:
        raise JDExtractionError("Pasted text is too short to treat as a job description.")
    result = extract_fields_from_text(cleaned)
    result["source_url"] = None
    result["apply_url"] = None
    result["source_label"] = source_label
    return result


def extract_from_pdf(content: bytes) -> dict[str, Any]:
    if not content:
        raise JDExtractionError("Empty PDF upload.")
    try:
        document = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise JDExtractionError("Unable to open PDF.", details={"error": str(exc)}) from exc
    try:
        parts: list[str] = []
        for page in document:
            parts.append(page.get_text("text") or "")
        text = "\n".join(parts).strip()
    finally:
        document.close()
    if not text:
        raise JDExtractionError(
            "No extractable text found in PDF. Scanned/image-only PDFs are not supported without OCR."
        )
    result = extract_fields_from_text(text)
    result["source_url"] = None
    result["apply_url"] = None
    result["source_label"] = "pdf_upload"
    return result


def _read_limited(response: httpx.Response, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_bytes():
        total += len(chunk)
        if total > max_bytes:
            raise JDExtractionError(
                f"Response exceeded maximum allowed size ({max_bytes} bytes).",
                details={"max_bytes": max_bytes},
            )
        chunks.append(chunk)
    return b"".join(chunks)


def extract_from_url(url: str, settings: Settings, client: httpx.Client | None = None) -> dict[str, Any]:
    """Fetch JD text from a URL using connection-pinned HTTP.

    The optional ``client`` argument is accepted for API compatibility but is
    **not** used for URL fetches — unpinned httpx would not guarantee the
    TCP connection targets a validated public IP (DNS rebinding risk).
    """
    del client  # explicit: do not use unpinned client for URL fetch
    max_redirects = max(1, int(getattr(settings, "JD_MAX_REDIRECTS", 5)))
    max_bytes = max(10_000, int(getattr(settings, "JD_MAX_RESPONSE_BYTES", 2_000_000)))
    timeout = float(getattr(settings, "JOB_HTTP_TIMEOUT_SECONDS", 15.0))

    from app.modules.job_discovery.pinned_http import pinned_request

    try:
        pinned = pinned_request(
            url,
            timeout=timeout,
            max_bytes=max_bytes,
            max_redirects=max_redirects,
        )
    except UnsafeURLError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise JDExtractionError("Failed to fetch URL.", details={"error": str(exc)}) from exc

    current = pinned.final_url
    if pinned.status_code >= 400:
        raise JDExtractionError(
            f"Upstream returned HTTP {pinned.status_code}.",
            details={"status_code": pinned.status_code, "url": current, "pinned_ip": pinned.pinned_ip},
        )

    content_type = (pinned.headers.get("content-type") or "").lower()
    body = pinned.content

    if "pdf" in content_type or current.lower().endswith(".pdf"):
        result = extract_from_pdf(body)
        result["source_url"] = current
        result["apply_url"] = current
        result["source_label"] = "url_pdf"
        return result

    text_body = body.decode("utf-8", errors="replace")
    if (
        "html" in content_type
        or text_body.lstrip().lower().startswith("<!doctype")
        or "<html" in text_body[:500].lower()
    ):
        text_body = _strip_html(text_body)
    text_body = text_body.strip()
    if len(text_body) < 20:
        raise JDExtractionError("Fetched page did not contain enough text to extract a JD.")
    result = extract_fields_from_text(text_body)
    result["source_url"] = current
    result["apply_url"] = current
    result["source_label"] = "url"
    if not result.get("company_name"):
        host = urlparse(current).hostname or ""
        host = host.removeprefix("www.")
        if host:
            result["company_name"] = host.split(".")[0].title()
            result["company_name_is_heuristic"] = True
            result.setdefault("extraction_notes", []).append(
                "company_name inferred from URL hostname (heuristic — not verified)"
            )
    return result
