"""Page text (Trafilatura) and LLM figure extraction with a fixed schema (architecture.md §4.5).

The page is untrusted: it reaches the model only inside `untrusted_*` variables, which the
gateway wraps in <untrusted_content> blocks, and the model can only answer with
ExtractionResult. Every figure is then checked by validate.py against the full page text.

PDFs: no PDF text library is installed (pypdf/pdfminer), so PDF pages are skipped with
UnsupportedContent. Adding pypdf would let `page_text` handle them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import trafilatura

from apps.agent.llm import schemas
from apps.agent.llm.gateway import get_gateway
from apps.evidence.fetcher import HTML_TYPES, FetchedPage

PROMPT_ID = "extract_figures.v1"
DEFAULT_MAX_LLM_CHARS = 12_000
_DIGIT = re.compile(r"\d")


class UnsupportedContent(Exception):
    pass


@dataclass(frozen=True)
class PageText:
    text: str
    title: str | None = None
    publication_date: date | None = None
    sitename: str | None = None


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


def page_text(page: FetchedPage) -> PageText:
    if page.content_type == "application/pdf":
        raise UnsupportedContent("PDF text extraction needs a PDF library; page skipped")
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
    max_chars: int = DEFAULT_MAX_LLM_CHARS,
) -> schemas.ExtractionResult:
    """One gateway call. Page-derived text goes only into `untrusted_*` variables."""
    variables = {
        "figure_types": list(figure_types) or ["other"],
        "geography": geography or "any",
        "year": year or "any",
        "untrusted_topic": topic,
        "untrusted_page_url": url,
        "untrusted_page_title": page.title or "",
        "untrusted_page_text": select_for_llm(page.text, topic, max_chars),
    }
    return get_gateway().structured(
        PROMPT_ID, variables, schemas.ExtractionResult, confidentiality=confidentiality
    )
