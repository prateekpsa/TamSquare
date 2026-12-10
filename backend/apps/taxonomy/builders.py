"""Turn official downloads into normalised CSV rows (pure functions; tested offline).

Code rows:        code, title, level, parent, description
Concordance rows: from_code, to_code, relation, weight
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import openpyxl


@dataclass(frozen=True)
class CodeRow:
    code: str
    title: str
    level: int
    parent: str
    description: str = ""


@dataclass(frozen=True)
class ConcordanceRow:
    from_code: str
    to_code: str
    relation: str  # exact | partial
    weight: str = ""


def _clean(text: object) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _rows(path: Path, sheet: int = 0) -> Iterable[tuple[object, ...]]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    yield from wb.worksheets[sheet].iter_rows(values_only=True)


# --- NAICS 2022 ------------------------------------------------------------------------

_NAICS_SECTOR_RANGES = {"31": "31-33", "32": "31-33", "33": "31-33", "44": "44-45",
                        "45": "44-45", "48": "48-49", "49": "48-49"}  # fmt: skip


def naics_codes(codes_xlsx: Path, descriptions_xlsx: Path) -> list[CodeRow]:
    descriptions: dict[str, str] = {}
    for row in list(_rows(descriptions_xlsx))[1:]:
        code, _title, desc = (_clean(c) for c in row[:3])
        if code:
            descriptions[code] = desc[:4000]
    result = []
    for row in _rows(codes_xlsx):
        code, title = _clean(row[1]), _clean(row[2])
        if not code or not re.fullmatch(r"\d{2,6}|\d{2}-\d{2}", code):
            continue
        if "-" in code or len(code) == 2:
            level, parent = 1, ""
        else:
            level = len(code) - 1
            parent = code[:-1] if len(code) > 3 else _NAICS_SECTOR_RANGES.get(code[:2], code[:2])
        result.append(CodeRow(code, title, level, parent, descriptions.get(code, "")))
    return result


def naics_to_isic(concordance_xlsx: Path) -> list[ConcordanceRow]:
    pairs: dict[tuple[str, str], str] = {}
    for row in list(_rows(concordance_xlsx))[1:]:
        part_naics, naics, _t, part_isic, isic = (_clean(c) for c in row[:5])
        if not naics or naics == "0" or not isic:
            continue
        isic = isic.zfill(4) if isic.isdigit() else isic
        relation = "partial" if (part_naics or part_isic) else "exact"
        if pairs.get((naics, isic)) != "partial":
            pairs[(naics, isic)] = relation
    # A code linked to several targets is only partly in each of them.
    targets: dict[str, int] = defaultdict(int)
    for naics, _isic in pairs:
        targets[naics] += 1
    return [
        ConcordanceRow(n, i, "partial" if targets[n] > 1 else rel)
        for (n, i), rel in sorted(pairs.items())
    ]


# --- ISIC Rev. 4 and NIC 2008 ------------------------------------------------------------


def isic_codes(structure_txt: Path) -> list[CodeRow]:
    reader = csv.reader(io.StringIO(structure_txt.read_text(encoding="utf-8-sig")))
    next(reader)
    result: list[CodeRow] = []
    section = ""
    for code, title in reader:
        code, title = code.strip(), _clean(title)
        if re.fullmatch(r"[A-Z]", code):
            section = code
            result.append(CodeRow(code, title, 1, ""))
        elif re.fullmatch(r"\d{2,4}", code):
            parent = section if len(code) == 2 else code[:-1]
            result.append(CodeRow(code, title, len(code), parent))
    return result


def nic_from_isic(isic: list[CodeRow]) -> list[CodeRow]:
    """NIC 2008 follows ISIC Rev. 4 exactly down to the 4-digit class.

    The national 5-digit sub-classes are published only as a PDF by MoSPI and are not
    loaded yet (see data/taxonomy/README.md).
    """
    return [
        CodeRow(r.code, r.title, r.level, r.parent, "Same as ISIC Rev. 4 at this level.")
        for r in isic
    ]


def identity_concordance(rows: list[CodeRow], min_level: int = 2) -> list[ConcordanceRow]:
    return [ConcordanceRow(r.code, r.code, "exact", "1") for r in rows if r.level >= min_level]


# --- NACE Rev. 2.1 --------------------------------------------------------------------------


def nace_codes(codelist_tsv: Path) -> list[CodeRow]:
    """Eurostat code list (with aggregates) → the classification's own codes.

    Eurostat writes C1011; the official notation is 10.11 (section letter dropped).
    """
    result = []
    for line in codelist_tsv.read_text(encoding="utf-8").splitlines():
        code, _, title = line.partition("\t")
        title = _clean(title)
        if re.fullmatch(r"[A-Z]", code):
            result.append(CodeRow(code, title, 1, ""))
        elif m := re.fullmatch(r"([A-Z])(\d{2})(\d?)(\d?)", code):
            section, division, group, klass = m.groups()
            if klass:
                result.append(
                    CodeRow(f"{division}.{group}{klass}", title, 4, f"{division}.{group}")
                )
            elif group:
                result.append(CodeRow(f"{division}.{group}", title, 3, division))
            else:
                result.append(CodeRow(division, title, 2, section))
    return result


# --- UK SIC 2007 ------------------------------------------------------------------------------


def uk_sic_codes(structure_xlsx: Path) -> list[CodeRow]:
    """Levels: section (A), division (01), group (011), class (0111), 5-digit code (01110).

    The 5-digit form is what Companies House and the ONS use on records.
    """
    result: list[CodeRow] = []
    for row in list(_rows(structure_xlsx))[1:]:
        title = _clean(row[0])
        section, division, group, klass, _sub, finest, heading = (_clean(c) for c in row[1:8])
        heading = heading.lower()
        if not title:
            continue
        if heading == "section":
            result.append(CodeRow(section, title, 1, ""))
        elif heading == "division":
            result.append(CodeRow(division, title, 2, section))
        elif heading == "group":
            result.append(CodeRow(group, title, 3, division))
        elif heading == "class":
            result.append(CodeRow(klass, title, 4, group))
            if len(finest) == 5:  # class without sub-classes: its 5-digit code (e.g. 01110)
                result.append(CodeRow(finest, title, 5, klass))
        elif heading == "sub class" and len(finest) == 5:
            result.append(CodeRow(finest, title, 5, klass))
    return result


def uk_sic_to_isic_divisions(uk: list[CodeRow]) -> list[ConcordanceRow]:
    """UK SIC 2007 divisions equal NACE Rev. 2 divisions, which equal ISIC Rev. 4 divisions."""
    return [ConcordanceRow(r.code, r.code, "exact", "1") for r in uk if r.level == 2]


# --- HS 2022 ------------------------------------------------------------------------------------


def hs_codes(comtrade_json: Path) -> list[CodeRow]:
    body = json.loads(comtrade_json.read_text(encoding="utf-8"))
    level_of = {2: 1, 4: 2, 6: 3}
    result = []
    for item in body["results"]:
        level = level_of.get(int(item.get("aggrlevel", 0)))
        if level is None:
            continue
        code = str(item["id"])
        title = _clean(re.sub(rf"^{re.escape(code)}\s*-\s*", "", item["text"]))
        parent = "" if level == 1 else str(item.get("parent", ""))
        result.append(CodeRow(code, title, level, parent))
    return result


# --- CSV I/O ------------------------------------------------------------------------------------

CODE_FIELDS = ("code", "title", "level", "parent", "description")
CONCORDANCE_FIELDS = ("from_code", "to_code", "relation", "weight")


def write_codes(path: Path, rows: list[CodeRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(CODE_FIELDS)
        for r in rows:
            writer.writerow([r.code, r.title, r.level, r.parent, r.description])


def write_concordance(path: Path, rows: list[ConcordanceRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(CONCORDANCE_FIELDS)
        for r in rows:
            writer.writerow([r.from_code, r.to_code, r.relation, r.weight])


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))
