"""Excel export (architecture.md §4.9): Estimate, SAM-SOM, Methods, Assumptions, Sources."""

from __future__ import annotations

import io
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from apps.exports.builders import ExportData, num

_INJECTION_PREFIXES = ("=", "+", "-", "@")
_BOLD = Font(bold=True)


def safe(value: Any) -> Any:
    """Cell value: Decimals stay numbers; text that a spreadsheet would run is escaped."""
    if value is None or isinstance(value, Decimal | int | bool):
        return value
    text = str(value)
    return "'" + text if text.startswith(_INJECTION_PREFIXES) else text


def _sheet(wb: Workbook, title: str, header: list[str], rows: Iterable[list[Any]]) -> Worksheet:
    ws = wb.create_sheet(title)
    ws.append(header)
    for cell in ws[1]:
        cell.font = _BOLD
    for row in rows:
        ws.append([safe(v) for v in row])
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 60)
    return ws


def build_xlsx(data: ExportData) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)  # type: ignore[arg-type]
    e = data.estimate
    spec = data.spec or {}
    ws = _sheet(
        wb,
        "Estimate",
        ["Field", "Value"],
        [
            ["Question", e.question],
            ["Estimate ID", str(e.pk)],
            ["Revision", data.revision],
            ["Currency", e.currency],
            *[[f"Spec: {k}", _text(v)] for k, v in spec.items()],
        ],
    )
    ws.append([])
    ws.append(["Measure", "Low", "Base", "High", "Currency", "Grade", "Divergence"])
    for cell in ws[ws.max_row]:
        cell.font = _BOLD
    for r in data.results:
        ws.append(
            [safe(r.measure), num(r.value_low), num(r.value_base), num(r.value_high),
             safe(r.currency), safe(r.grade), safe(r.divergence_driver or "")]
        )  # fmt: skip

    sam_rows: list[list[Any]] = [
        ["SAM segment", s.dimension, _text(s.values),
         s.share_assumption.key if s.share_assumption else None]
        for s in data.sam_segments
    ]  # fmt: skip
    if data.som is not None:
        som = data.som
        sam_rows.append(["SOM horizon (years)", "", som.horizon_years, None])
        for name in ("share", "conversion", "revenue_per_customer"):
            a = getattr(som, f"{name}_assumption")
            sam_rows.append([f"SOM {name.replace('_', ' ')}", "", "", a.key if a else None])
    for r in data.results:
        if r.measure in ("SAM", "SOM"):
            sam_rows.append([f"{r.measure} result (base)", "", num(r.value_base), r.currency])
    _sheet(wb, "SAM-SOM", ["Item", "Dimension", "Values", "Assumption / currency"], sam_rows)

    nodes = {str(n.pk): n for n in data.nodes}
    run_rows = [
        [r.measure, r.method, r.route, r.formula_id, r.status, num(r.value_low),
         num(r.value_base), num(r.value_high), num(r.weight), r.grade, r.notes]
        for r in data.runs
    ]  # fmt: skip
    ws = _sheet(
        wb,
        "Methods",
        ["Measure", "Method", "Route", "Formula", "Status", "Low", "Base", "High", "Weight",
         "Grade", "Notes"],
        run_rows,
    )  # fmt: skip
    ws.append([])
    ws.append(["Calc node", "Label", "Formula", "Expression", "Unit", "Low", "Base", "High",
               "Inputs"])  # fmt: skip
    for cell in ws[ws.max_row]:
        cell.font = _BOLD
    by_node: dict[str, list[str]] = {}
    for i in data.inputs:
        ref = (
            f"fact:{i.fact.label}" if i.fact else
            f"assumption:{i.assumption.key}" if i.assumption else
            f"node:{nodes[str(i.input_node_id)].key}" if str(i.input_node_id) in nodes else "node"
        )  # fmt: skip
        by_node.setdefault(str(i.node_id), []).append(f"{i.role}={ref}")
    for n in data.nodes:
        ws.append([safe(v) for v in (
            n.key, n.label, n.formula_id, n.expression, n.unit, num(n.value_low),
            num(n.value_base), num(n.value_high), "; ".join(by_node.get(str(n.pk), [])),
        )])  # fmt: skip

    _sheet(
        wb,
        "Assumptions",
        ["Key", "Label", "Unit", "Currency", "Low", "Base", "High", "Version used",
         "Current version", "Origin", "Rationale"],
        [
            [u.assumption.key, u.assumption.label, u.assumption.unit, u.assumption.currency,
             num(u.low), num(u.base), num(u.high), u.version, u.assumption.version,
             u.assumption.origin, u.rationale]
            for u in data.assumptions
        ],
    )  # fmt: skip

    ws = _sheet(
        wb,
        "Sources",
        ["Fact ID", "Label", "Value", "Unit", "Currency", "Period", "Geography", "Tier",
         "Source", "Publisher", "Licence", "Source URL", "Citation"],
        [
            [str(f.pk), f.label, num(f.value), f.unit, f.currency, f.period_label, f.geography,
             f.tier, f.source.name, f.report.publisher if f.report else f.source.publisher,
             f.source.licence_name, f.source_url, citation.text]
            for f, citation in data.cited_facts
        ],
    )  # fmt: skip
    for row, fact in enumerate(data.facts, start=2):
        if fact.source_url.lower().startswith(("https://", "http://")):
            cell = ws.cell(row=row, column=12)
            cell.hyperlink = fact.source_url
            cell.style = "Hyperlink"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _text(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(_text(v) for v in value)
    if isinstance(value, dict):
        return "; ".join(f"{k}: {_text(v)}" for k, v in value.items())
    return "" if value is None else str(value)
