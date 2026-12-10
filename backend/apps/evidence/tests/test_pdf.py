"""PDF pages: text per page with page numbers, bad PDFs skipped, and a quoted fact end to end."""

from __future__ import annotations

import io
from decimal import Decimal
from typing import Any

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from apps.estimates.models import Estimate
from apps.evidence import extract
from apps.evidence.fetcher import FetchedPage
from apps.evidence.pipeline import EvidenceRequest, gather_evidence
from apps.evidence.tests.conftest import MockWeb, extraction, figure
from core.storage import get_storage
from tests.factories import EstimateFactory

QUOTE = "The Standard plan costs $189 per month per clinic in 2026, billed annually."
PAGES = [
    ["VetSoft market report 2026", "Prepared for small animal clinics in the United States."],
    ["Pricing", QUOTE],
]


def make_pdf(pages: list[list[str]], *, password: str | None = None) -> bytes:
    """A tiny PDF with one Helvetica text line per string."""
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        ops = ["BT", "/F1 11 Tf", "14 TL", "72 720 Td"]
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops += [f"({escaped}) Tj", "T*"]
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
    writer.add_metadata({"/Title": "VetSoft market report"})
    if password:
        writer.encrypt(user_password=password, algorithm="RC4-128")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _fetched(content: bytes) -> FetchedPage:
    return FetchedPage("https://www.example.com/r.pdf", 200, "application/pdf", None, content, "")


def test_pdf_text_keeps_page_numbers_and_maps_quotes_to_pages() -> None:
    text = extract.page_text(_fetched(make_pdf(PAGES)))
    assert QUOTE in text.text
    assert [n for n, _ in text.pages] == [1, 2]
    assert text.title == "VetSoft market report"
    assert extract.page_ref_for(text, QUOTE) == "p. 2"
    assert extract.page_ref_for(text, "Prepared for small   animal clinics") == "p. 1"
    spanning = "in the United States. Pricing The Standard plan"
    assert extract.page_ref_for(text, spanning) == "pp. 1-2"
    assert extract.page_ref_for(text, "not in the document at all") is None


def test_pdf_page_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_PDF_PAGES", 1)
    text = extract.pdf_text(make_pdf(PAGES))
    assert [n for n, _ in text.pages] == [1]
    assert QUOTE not in text.text


@pytest.mark.parametrize(
    "content",
    [
        make_pdf(PAGES, password="secret"),
        b"%PDF-1.7\n1 0 obj << /Type /Catalog >> garbage",
        b"not a pdf at all",
    ],
    ids=["encrypted", "malformed", "garbage"],
)
def test_bad_pdfs_are_unsupported_not_crashes(content: bytes) -> None:
    with pytest.raises(extract.UnsupportedContent):
        extract.page_text(_fetched(content))


def test_a_bad_page_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    from pypdf import PageObject

    real = PageObject.extract_text

    def flaky(self: PageObject, *args: Any, **kwargs: Any) -> str:
        if "Pricing" not in real(self, *args, **kwargs):
            raise ValueError("broken content stream")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(PageObject, "extract_text", flaky)
    text = extract.pdf_text(make_pdf(PAGES))
    assert [n for n, _ in text.pages] == [2]


@pytest.mark.django_db
def test_pdf_page_yields_a_validated_fact_with_page_ref(
    sources: None, fake_llm: Any, mock_web: MockWeb
) -> None:
    url = "https://www.vetsoft.example/report.pdf"
    mock_web.add_page(url, make_pdf(PAGES), "application/pdf")
    fake_llm.add("evidence_queries.v1", {"queries": ["veterinary practice software pricing US"]})
    # The model's page_ref is replaced by the page the quote is actually on.
    fake_llm.add("extract_figures.v1", extraction(figure(page_ref="p. 99")))
    estimate: Estimate = EstimateFactory.create(target_year=2026, confidentiality="internal")

    facts = gather_evidence(
        estimate=estimate,
        requests=[EvidenceRequest("veterinary software price", ("price",), "US", 2026)],
        fetcher=mock_web.fetcher(),
    )

    assert len(facts) == 1
    fact = facts[0]
    assert fact.value == Decimal("189")
    assert fact.tier in {"C", "D"}
    assert fact.quote == QUOTE
    assert fact.page_ref == "p. 2"
    assert fact.snapshot is not None
    assert fact.snapshot.storage_key.endswith(".pdf")
    assert get_storage().get(fact.snapshot.storage_key).startswith(b"%PDF")
