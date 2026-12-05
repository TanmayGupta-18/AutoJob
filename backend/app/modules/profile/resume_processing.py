"""Private document validation, text extraction, and deterministic parsing."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document


PARSER_VERSION = "deterministic-v1"
MAX_PDF_PAGES = 100
MAX_EXTRACTED_CHARS = 500_000
MAX_DOCX_ENTRIES = 2_000
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024

SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "education": (
        "education", "academic background", "qualifications",
        "educational qualifications", "academic qualifications",
    ),
    "experience": (
        "experience", "work experience", "employment",
        "professional experience", "work history",
        "professional history", "career history",
    ),
    "skills": (
        "skills", "technical skills", "core skills", "expertise",
        "technical proficiencies", "key skills", "competencies",
    ),
    "projects": (
        "projects", "personal projects", "key projects",
        "academic projects", "project experience",
    ),
    "certifications": (
        "certifications",
        "certificates",
        "licenses",
        "licences",
        "professional certifications",
        "certifications & training",
        "certifications and training",
    ),
    "achievements": (
        "achievements", "awards", "honors", "accomplishments",
        "awards and achievements",
    ),
}
HEADING_LOOKUP = {
    re.sub(r"[^a-z]", "", alias.lower()): section
    for section, aliases in SECTION_ALIASES.items()
    for alias in aliases
}


class ResumeProcessingError(ValueError):
    """An uploaded file is invalid or cannot be read safely."""


def safe_display_filename(filename: str | None) -> str:
    """Return a bounded display name; never use it to construct a storage path."""
    basename = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(char for char in basename if char.isprintable()).strip()
    if not cleaned or cleaned in {".", ".."}:
        raise ResumeProcessingError("A valid PDF or DOCX filename is required.")
    return cleaned[:255]


def extract_document(filename: str, content: bytes, max_bytes: int) -> tuple[str, str, str]:
    """Validate file bytes and return (extension, mime type, extracted text)."""
    display_name = safe_display_filename(filename)
    extension = Path(display_name).suffix.lower()
    if extension not in {".pdf", ".docx"}:
        raise ResumeProcessingError("Only PDF and DOCX resumes are supported.")
    if not content:
        raise ResumeProcessingError("The uploaded file is empty.")
    if len(content) > max_bytes:
        raise ResumeProcessingError(f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.")

    try:
        if extension == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise ResumeProcessingError("The file extension does not match a valid PDF document.")
            text = _extract_pdf(content)
            mime_type = "application/pdf"
        else:
            _validate_docx_archive(content)
            text = _extract_docx(content)
            mime_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    except ResumeProcessingError:
        raise
    except Exception as exc:
        raise ResumeProcessingError("The document is malformed or could not be read.") from exc

    text = _clean_extracted_text(text)
    if not text:
        raise ResumeProcessingError(
            "No selectable text was found. Scanned resumes need OCR, which is not enabled."
        )
    if len(text) > MAX_EXTRACTED_CHARS:
        raise ResumeProcessingError("The extracted text exceeds the supported document limit.")
    return extension, mime_type, text


def _extract_pdf(content: bytes) -> str:
    document = pymupdf.open(stream=content, filetype="pdf")
    try:
        if document.is_encrypted:
            raise ResumeProcessingError("Password-protected PDFs are not supported.")
        if document.page_count < 1 or document.page_count > MAX_PDF_PAGES:
            raise ResumeProcessingError(f"PDFs must contain between 1 and {MAX_PDF_PAGES} pages.")
        return "\n".join(page.get_text("text") for page in document)
    finally:
        document.close()


def _validate_docx_archive(content: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) > MAX_DOCX_ENTRIES:
            raise ResumeProcessingError("The DOCX package contains too many archive entries.")
        if "[Content_Types].xml" not in names or "word/document.xml" not in names:
            raise ResumeProcessingError("The file extension does not match a valid DOCX document.")
        if any("vbaproject.bin" in name.lower() for name in names):
            raise ResumeProcessingError("Macro-enabled documents are not supported.")
        total_size = sum(entry.file_size for entry in entries)
        if total_size > MAX_DOCX_UNCOMPRESSED_BYTES:
            raise ResumeProcessingError("The DOCX package expands beyond the supported size limit.")
        for entry in entries:
            if entry.compress_size and entry.file_size / entry.compress_size > 200:
                raise ResumeProcessingError("The DOCX package has a suspicious compression ratio.")
            if entry.filename.startswith(("/", "\\")) or ".." in Path(entry.filename).parts:
                raise ResumeProcessingError("The DOCX package contains an invalid path.")


def _extract_docx(content: bytes) -> str:
    document = Document(io.BytesIO(content))
    lines = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            values = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if values:
                lines.append(" | ".join(values))
    return "\n".join(lines)


def _clean_extracted_text(value: str) -> str:
    value = value.replace("\x00", "")
    value = value.replace("\r\n", "\n").replace("\r", "\n")

    cleaned: list[str] = []

    for line in value.splitlines():
        line = line.strip()

        if line:
            cleaned.append(line)
        elif cleaned and cleaned[-1] != "":
            cleaned.append("")

    return "\n".join(cleaned).strip()


def parse_resume(text: str) -> dict[str, Any]:
    """Parse resume text into grouped, reviewable section entries."""

    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").splitlines()

    email_match = re.search(
        r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, re.I
    )
    phone_match = re.search(
        r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)", text
    )

    lines = [line.strip() for line in raw_lines if line.strip()]
    profile: dict[str, str] = {}

    if lines and _looks_like_name(lines[0]):
        profile["full_name"] = lines[0][:200]

    if email_match:
        profile["email"] = email_match.group(0)[:320]

    if phone_match:
        profile["phone"] = re.sub(
            r"\s+", " ", phone_match.group(0)
        ).strip()[:32]

    section_names = (
        "education",
        "experience",
        "skills",
        "projects",
        "certifications",
        "achievements",
    )

    buckets: dict[str, list[str]] = {
        name: [] for name in section_names
    }

    current: str | None = None

    for raw_line in raw_lines:
        line = raw_line.strip()

        if not line:
            if current and buckets[current] and buckets[current][-1] != "":
                buckets[current].append("")
            continue

        heading = _section_heading(line)

        # "Key Projects" belongs to the current employer's experience entry.
        if (
            heading == "projects"
            and current == "experience"
            and re.sub(r"[^a-z]", "", line.lower()) == "keyprojects"
        ):
            buckets["experience"].append(line)
            continue

        if heading:
            current = heading
            continue

        if current:
            buckets[current].append(line)

    sections: dict[str, list[Any]] = {
        "education": _parse_grouped_items("education", buckets["education"]),
        "experience": _parse_grouped_items("experience", buckets["experience"]),
        "skills": _parse_skills(buckets["skills"]),
        "projects": _parse_grouped_items("projects", buckets["projects"]),
        "certifications": _parse_grouped_items(
            "certifications", buckets["certifications"]
        ),
        "achievements": _parse_grouped_items(
            "achievements", buckets["achievements"]
        ),
    }

    return {"profile": profile, "sections": sections}


def _looks_like_name(line: str) -> bool:
    if len(line) > 120 or "@" in line or ":" in line or "|" in line:
        return False
    if re.search(r"https?://|\d{4,}", line, re.I):
        return False
    if _section_heading(line):
        return False
    return len(re.findall(r"[A-Za-z][A-Za-z.'-]*", line)) >= 2


def _section_heading(line: str) -> str | None:
    normalized = re.sub(r"[^a-z]", "", line.lower())
    return HEADING_LOOKUP.get(normalized)


def _parse_skills(lines: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    for line in lines:
        if not line:
            continue

        for part in re.split(r"[,;|\u2022]", line):
            skill = part.strip(" \t-*•")
            key = skill.casefold()

            if skill and len(skill) <= 150 and key not in seen:
                found.append(skill)
                seen.add(key)

    return found


def _normalize_line(line: str) -> str:
    return re.sub(r"[\u200b\u200c\u200d\ufeff]", "", line).strip()


def _is_bullet(line: str) -> bool:
    line = _normalize_line(line)
    return bool(re.match(r"^\s*[-*•▪◦‣]\s*", line))


def _contains_date(line: str) -> bool:
    return bool(
        re.search(
            r"\b(?:19|20)\d{2}\b|"
            r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
            r"[a-z]*\.?\s+\d{4}\b|"
            r"\b(?:present|current)\b",
            line,
            re.I,
        )
    )


def _split_entry_groups(
    lines: list[str], section: str = ""
) -> list[list[str]]:
    """Group experience entries by actual role headings."""
    if section == "certifications":
        groups: list[list[str]] = []
        current: list[str] = []

        for raw_line in lines:
            line = _normalize_line(raw_line)

            if not line:
                continue

            if _is_bullet(line):
                if current:
                    groups.append(current)
                current = [line]
            elif current:
                current.append(line)

        if current:
            groups.append(current)

        return groups
    if section == "experience":
        groups: list[list[str]] = []
        current: list[str] = []

        for raw_line in lines:
            line = _normalize_line(raw_line)

            if not line:
                if current:
                    groups.append(current)
                    current = []
                continue

            is_compact_heading = (
                "|" in line and _extract_date_range(line) is not None
            )

            is_at_heading = bool(
                re.search(r"\s+at\s+", line, re.I)
            )

            if is_at_heading:
                if current:
                    groups.append(current)

                current = [line]
                continue

            if is_compact_heading:
                # A standalone title immediately before a company/date
                # line belongs to the same experience entry.
                is_continuation = (
                    len(current) == 1
                    and "|" not in current[0]
                    and not _contains_date(current[0])
                    and not _is_bullet(current[0])
                )

                if current and not is_continuation:
                    groups.append(current)
                    current = []

                current.append(line)
                continue

            if not current:
                current = [line]
            else:
                current.append(line)

        if current:
            groups.append(current)

        return groups

    # Preserve the previous grouping behaviour for other sections.
    groups = []
    current = []
    current_has_date = False

    for raw_line in lines:
        line = _normalize_line(raw_line)

        if not line:
            if current:
                groups.append(current)
                current = []
                current_has_date = False
            continue

        if current and current_has_date and not _is_bullet(line):
            groups.append(current)
            current = []
            current_has_date = False

        current.append(line)

        if _contains_date(line):
            current_has_date = True

    if current:
        groups.append(current)

    return groups

def _parse_grouped_items(
    section: str, lines: list[str]
) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []

    for group in _split_entry_groups(lines, section):
        item = _parse_item_group(section, group)

        if item:
            items.append(item)

    return items



_DATE_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
    r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|"
    r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)

_DATE_VALUE = rf"(?:{_DATE_MONTH}\.?\s+\d{{4}}|\d{{4}})"

_DATE_RANGE_PATTERN = re.compile(
    rf"(?P<start>{_DATE_VALUE})\s*"
    rf"(?:-|[\u2013\u2014]|to)\s*"
    rf"(?P<end>{_DATE_VALUE}|present|current)",
    re.I,
)


def _extract_date_range(line: str) -> tuple[str, str] | None:
    match = _DATE_RANGE_PATTERN.search(line)

    if not match:
        return None

    prefix = line[:match.start()].strip(" ,|-\t")
    date_range = match.group(0).strip()

    return prefix, date_range


def _parse_item_group(
    section: str, lines: list[str]
) -> dict[str, str]:
    cleaned = [
        re.sub(r"^\s*[-*•▪◦‣]\s*", "", _normalize_line(line)).strip()
        for line in lines
        if _normalize_line(line)
    ]

    if not cleaned:
        return {}

    source_excerpt = "\n".join(lines)[:4000]
    first_line = cleaned[0]
    remaining = cleaned[1:]

    item: dict[str, str] = {
        "title": first_line[:255],
        "source_excerpt": source_excerpt,
    }

    # Parse compact headings such as:
    # Project Manager | Tech Mahindra Ltd Sep 2024 – Dec 2025
    if "|" in first_line:
        if section == "experience":
            title_part, right_part = first_line.split("|", 1)
            item["title"] = title_part.strip()[:255]

            date_parts = _extract_date_range(right_part)

            if date_parts:
                organization, date_range = date_parts

                if organization:
                    item["organization"] = organization[:255]

                item["date_range"] = date_range[:120]
            else:
                item["organization"] = right_part.strip()[:255]

        else:
            parts = [
                part.strip()
                for part in first_line.split("|")
                if part.strip()
            ]

            if parts:
                item["title"] = parts[0][:255]

            if section == "education" and len(parts) > 1:
                item["institution"] = parts[1][:255]

            if len(parts) > 2:
                item["date_range"] = parts[2][:120]

            if len(parts) > 3:
                remaining.insert(0, " | ".join(parts[3:]))

    # Handle formats such as "Developer at Company".
    if section == "experience":
        match = re.match(r"(.+?)\s+at\s+(.+)$", item["title"], re.I)

        if match:
            item["title"] = match.group(1).strip()[:255]
            item.setdefault("organization", match.group(2).strip()[:255])

    details: list[str] = []

    for line in remaining:
        date_parts = _extract_date_range(line)

        if date_parts and "date_range" not in item:
            prefix, date_range = date_parts
            item["date_range"] = date_range[:120]

            if section == "experience" and prefix and "organization" not in item:
                item["organization"] = prefix[:255]
            elif prefix:
                details.append(prefix)

            continue

        if (
            section == "education"
            and _contains_date(line)
            and "date_range" not in item
        ):
            item["date_range"] = line[:120]
            continue

        if section == "experience" and "organization" not in item:
            item["organization"] = line[:255]
            continue

        if section == "education" and "institution" not in item:
            item["institution"] = line[:255]
            continue

        details.append(line)

    if details:
        item["details"] = "\n".join(details)[:4000]

    return item

def _looks_like_name(line: str) -> bool:
    if len(line) > 120 or "@" in line or ":" in line or "|" in line:
        return False
    if re.search(r"https?://|\d{4,}", line, re.I):
        return False
    if _section_heading(line):
        return False
    return len(re.findall(r"[A-Za-z][A-Za-z.'-]*", line)) >= 2


def _section_heading(line: str) -> str | None:
    normalized = re.sub(r"[^a-z]", "", line.lower())
    return HEADING_LOOKUP.get(normalized)


def _parse_skills(lines: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for line in lines:
        for part in re.split(r"[,;|\u2022]", line):
            skill = part.strip(" \t-*")
            key = skill.casefold()
            if skill and len(skill) <= 150 and key not in seen:
                found.append(skill)
                seen.add(key)
    return found


def _parse_item(section: str, line: str) -> dict[str, str]:
    parts = [part.strip() for part in re.split(r"\s+[|\u2022]\s+", line) if part.strip()]
    item: dict[str, str] = {"title": parts[0][:255], "source_excerpt": line[:2000]}
    if section == "education" and len(parts) > 1:
        item["institution"] = parts[1][:255]
    elif section == "experience":
        match = re.match(r"(.+?)\s+at\s+([^|,]+)(.*)$", line, re.I)
        if match:
            item["title"] = match.group(1).strip()[:255]
            item["organization"] = match.group(2).strip()[:255]
            if match.group(3).strip(" ,|"):
                item["date_range"] = match.group(3).strip(" ,|")[:120]
        elif len(parts) > 1:
            item["organization"] = parts[1][:255]
    elif len(parts) > 1:
        item["details"] = " | ".join(parts[1:])[:2000]
    return item
