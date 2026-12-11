"""Page text (Trafilatura) and LLM figure extraction with a fixed schema (architecture.md §4.5).

The page is untrusted: it reaches the model only inside `untrusted_*` variables, which the
gateway wraps in <untrusted_content> blocks, and the model can only answer with
ExtractionResult. Every figure is then checked by validate.py against the full page text.

PDFs: pypdf reads the text layer of the first MAX_PDF_PAGES pages (capped at MAX_PDF_CHARS).
Only page text and document metadata are read: no JavaScript, forms, attachments or links.
Encrypted (unless openable with the empty password) or unreadable PDFs raise
UnsupportedContent; a single bad page is skipped. Page numbers are kept in PageText.pages, and
each figure's page_ref is set by finding its quote on a page, never taken from the model.
"""

from __future__ import annotations

import io
import itertools
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import trafilatura
from django.conf import settings
from pypdf import PdfReader

from apps.agent.llm import schemas
from apps.agent.llm.gateway import get_gateway
from apps.evidence.fetcher import HTML_TYPES, FetchedPage
from apps.evidence.validate import normalise_text
from core.logging import get_logger

log = get_logger(__name__)

PROMPT_ID = "extract_figures.v3"
DEFAULT_MAX_LLM_CHARS = 12_000
MAX_PDF_PAGES = 40
MAX_PDF_CHARS = 400_000
_DIGIT = re.compile(r"\d")


class UnsupportedContent(Exception):
    pass


@dataclass(frozen=True)
class PageText:
    text: str
    title: str | None = None
    publication_date: date | None = None
    sitename: str | None = None
    pages: tuple[tuple[int, str], ...] = ()  # PDFs only: (1-based page number, page text)


def _decode(content: bytes, charset: str | None) -> str:
    for encoding in (charset, "utf-8"):
        if not encoding:
            continue
        try:
            return content.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return content.decode("utf-8", errors="replace")


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def pdf_text(content: bytes) -> PageText:
    """Text of the first MAX_PDF_PAGES pages; pages joined by blank lines."""
    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnsupportedContent("encrypted PDF")
        count = len(reader.pages)
    except UnsupportedContent:
        raise
    except Exception as exc:  # pypdf raises many types on malformed input
        raise UnsupportedContent(f"unreadable PDF ({type(exc).__name__})") from exc

    pages: list[tuple[int, str]] = []
    total = 0
    for number in range(1, min(count, MAX_PDF_PAGES) + 1):
        try:
            text = (reader.pages[number - 1].extract_text() or "").strip()
        except Exception as exc:  # one bad page is skipped, not fatal
            log.info("pdf_page_skipped", page=number, error=type(exc).__name__)
            continue
        if not text:
            continue
        text = text[: MAX_PDF_CHARS - total]
        pages.append((number, text))
        total += len(text) + 2
        if total >= MAX_PDF_CHARS:
            break
    if not pages:
        raise UnsupportedContent("no text could be extracted from the PDF")

    title: str | None = None
    created: date | None = None
    try:
        meta = reader.metadata
        if meta is not None:
            title = (str(meta.title).strip()[:500] if meta.title else None) or None
            created = meta.creation_date.date() if meta.creation_date else None
    except Exception as exc:  # bad metadata is not a reason to drop the text
        log.info("pdf_metadata_skipped", error=type(exc).__name__)
    return PageText(
        text="\n\n".join(text for _, text in pages),
        title=title,
        publication_date=created,
        pages=tuple(pages),
    )


def page_ref_for(page: PageText, quote: str) -> str | None:
    """'p. 12' for the page holding the quote ('pp. 12-13' across a break); None if not a
    PDF or the quote is on no page."""
    if not page.pages:
        return None
    needle = normalise_text(quote)
    texts = [(n, normalise_text(t)) for n, t in page.pages]
    for number, text in texts:
        if needle in text:
            return f"p. {number}"
    for (a, ta), (b, tb) in itertools.pairwise(texts):
        if needle in f"{ta} {tb}":
            return f"pp. {a}-{b}"
    return None


def page_text(page: FetchedPage) -> PageText:
    if page.content_type == "application/pdf":
        return pdf_text(page.content)
    if page.content_type == "text/plain":
        return PageText(text=_decode(page.content, page.charset))
    if page.content_type not in HTML_TYPES:
        raise UnsupportedContent(f"content type {page.content_type!r}")
    html = _decode(page.content, page.charset)
    text = trafilatura.extract(
        html,
        url=page.url,
        include_comments=False,
        include_tables=True,
        include_images=False,
        include_links=False,
        favor_recall=True,
    )
    if not text:
        text = trafilatura.html2txt(html) or ""
    if not text.strip():
        raise UnsupportedContent("no text could be extracted")
    meta = trafilatura.extract_metadata(html, default_url=page.url)
    return PageText(
        text=text,
        title=(meta.title if meta else None) or None,
        publication_date=_parse_date(meta.date if meta else None),
        sitename=(meta.sitename if meta else None) or None,
    )


def select_for_llm(text: str, topic: str, limit: int) -> str:
    """Keep the page within the model's budget: paragraphs with numbers first, topic words
    ranked higher, original order preserved. Validation still uses the full page text."""
    if len(text) <= limit:
        return text
    words = {w for w in re.findall(r"[a-z]{4,}", topic.lower())}
    paragraphs = [p for p in text.split("\n") if p.strip()]
    scored = sorted(
        range(len(paragraphs)),
        key=lambda i: (
            -bool(_DIGIT.search(paragraphs[i])),
            -sum(w in paragraphs[i].lower() for w in words),
            i,
        ),
    )
    chosen: set[int] = set()
    total = 0
    for i in scored:
        size = len(paragraphs[i]) + 1
        if total + size > limit:
            continue
        chosen.add(i)
        total += size
    return "\n".join(paragraphs[i] for i in sorted(chosen))


def extract_figures(
    page: PageText,
    *,
    url: str,
    topic: str,
    figure_types: tuple[str, ...],
    geography: str | None,
    year: int | None,
    confidentiality: str,
    max_chars: int | None = None,
) -> schemas.ExtractionResult:
    """One gateway call. Page-derived text goes only into `untrusted_*` variables."""
    variables = {
        "figure_types": list(figure_types) or ["other"],
        "geography": geography or "any",
        "year": year or "any",
        "untrusted_topic": topic,
        "untrusted_page_url": url,
        "untrusted_page_title": page.title or "",
        "untrusted_page_text": select_for_llm(
            page.text,
            topic,
            max_chars or int(getattr(settings, "EVIDENCE_LLM_MAX_CHARS", DEFAULT_MAX_LLM_CHARS)),
        ),
    }
    result = get_gateway().structured(
        PROMPT_ID, variables, schemas.ExtractionResult, confidentiality=confidentiality
    )
    if not page.pages:
        return result
    # PDF: the page reference comes from where the quote is, not from the model.
    figures = [
        f.model_copy(update={"page_ref": page_ref_for(page, f.quote)}) for f in result.figures
    ]
    return result.model_copy(update={"figures": figures})
