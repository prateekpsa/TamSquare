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
from collections.abc import Callable, Iterable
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


def nic_from_isic(isic: list[CodeRow], subclasses: Iterable[CodeRow] = ()) -> list[CodeRow]:
    """NIC 2008 follows ISIC Rev. 4 exactly down to the 4-digit class; the national 5-digit
    sub-classes (from the MoSPI publication, see nic_subclasses) hang below the classes."""
    rows = [
        CodeRow(r.code, r.title, r.level, r.parent, "Same as ISIC Rev. 4 at this level.")
        for r in isic
    ]
    classes = {r.code for r in isic if r.level == 4}
    return rows + [s for s in subclasses if s.parent in classes]


def identity_concordance(rows: list[CodeRow], min_level: int = 2) -> list[ConcordanceRow]:
    return [ConcordanceRow(r.code, r.code, "exact", "1") for r in rows if r.level >= min_level]


_NIC_SUBCLASS = re.compile(r"(\d{5})\s+(\S.*)")
_NIC_CLASS = re.compile(r"(\d{4})(\s+\S.*)?")  # the title is missing on a few class lines
_NIC_GROUP = re.compile(r"(\d{3})\s+\S.*")
_NIC_DIVISION = re.compile(r"division\s+(\d{2})\b.*", re.IGNORECASE)
_NIC_NOT_TITLE = re.compile(  # page numbers, page headers, section/division headings, notes
    r"\d{1,3}|(this (sub-)?class|section\b|division\b|group class|- ).*|class|description",
    re.IGNORECASE,
)


def pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def nic_subclasses(publication_text: str, classes: set[str]) -> list[CodeRow]:
    """NIC 2008 5-digit sub-classes from the text of MoSPI's NIC 2008 publication (Part II).

    In Part II each sub-class is a line "01111 Growing of wheat" below its 4-digit class line;
    long titles wrap onto the next line(s). Class descriptions follow the class line, never a
    sub-class line. A few sub-classes are misprinted with a prefix that is no class at all
    (e.g. 65020 under class 6520 Reinsurance): their code is rebuilt from the class they are
    listed under, and the description records the printed code. `classes` are the 4-digit
    classes (NIC 2008 = ISIC Rev. 4 at that level).
    """
    start = publication_text.find("{NIC-2008}")
    end = publication_text.find("Part-III", start)
    if start < 0 or end < 0:
        raise ValueError("NIC 2008 publication: Part II (detailed structure) not found")
    rows: dict[str, CodeRow] = {}
    group, klass, code, title = "", "", "", ""

    def flush() -> None:
        if not code:
            return
        fixed = code if code[:4] in classes or not klass else klass + code[4]
        note = "" if fixed == code else f"Printed as {code} in the MoSPI NIC 2008 publication."
        text = _clean(title.replace("\ufffd", "'"))
        rows.setdefault(fixed, CodeRow(fixed, text, 5, fixed[:4], note))

    for raw in publication_text[start:end].splitlines():
        line = raw.strip()
        if m := _NIC_SUBCLASS.fullmatch(line):
            flush()
            code, title = m.group(1), m.group(2)
            continue
        heading = _NIC_CLASS.fullmatch(line) or _NIC_GROUP.fullmatch(line)
        if code and line and not heading and not _NIC_NOT_TITLE.fullmatch(line):
            title += " " + line  # wrapped title
            continue
        flush()
        code, title = "", ""
        if m := _NIC_GROUP.fullmatch(line) or _NIC_DIVISION.fullmatch(line):
            group, klass = m.group(1), ""  # some group lines lack their code: fall back
        elif (m := _NIC_CLASS.fullmatch(line)) and group and m.group(1).startswith(group):
            klass = m.group(1)  # a bare 4-digit cross-reference ("see 2930") is not a class
    flush()
    return sorted(rows.values(), key=lambda r: r.code)


def nic_to_isic(nic: list[CodeRow]) -> list[Link]:
    """Levels 2–4 are ISIC Rev. 4 itself; a sub-class equals its class only if it is alone."""
    links = [(r.code, r.code, True) for r in nic if 2 <= r.level <= 4]
    return links + _subclass_links(nic, lambda klass: klass)


# --- Correspondence tables and chaining ------------------------------------------------------
#
# A link is (from_code, to_code, exact). Official tables flag partial links; a chained link
# (A→B→C) is exact only if every hop is exact and A and C correspond one-to-one. Everything
# else is "partial" with no weight: the tables give no shares to apportion values with.

Link = tuple[str, str, bool]


def one_to_one(links: Iterable[Link]) -> list[Link]:
    """Keep a link exact only if flagged exact and neither side has another link at that level.

    Codes of different lengths are different levels (e.g. UK SIC 0111 and 01110), so a class and
    its only sub-class may both be exact to the same target.
    """
    merged: dict[tuple[str, str], bool] = {}
    for a, b, exact in links:
        merged[(a, b)] = merged.get((a, b), False) or exact
    fan_out: dict[tuple[str, int], int] = defaultdict(int)
    fan_in: dict[tuple[str, int], int] = defaultdict(int)
    for a, b in merged:
        fan_out[(a, len(b))] += 1
        fan_in[(b, len(a))] += 1
    return [
        (a, b, exact and fan_out[(a, len(b))] == 1 and fan_in[(b, len(a))] == 1)
        for (a, b), exact in sorted(merged.items())
    ]


def compose(first: Iterable[Link], *hops: Iterable[Link]) -> list[Link]:
    """Chain correspondence tables: A→B then B→C gives A→C."""
    result = list(first)
    for hop in hops:
        by_from: dict[str, list[tuple[str, bool]]] = defaultdict(list)
        for b, c, exact in hop:
            by_from[b].append((c, exact))
        result = [(a, c, e1 and e2) for a, b, e1 in result for c, e2 in by_from.get(b, [])]
    return one_to_one(result)


def reverse_links(links: Iterable[Link]) -> list[Link]:
    return one_to_one((b, a, exact) for a, b, exact in links)


def concordance_rows(links: Iterable[Link]) -> list[ConcordanceRow]:
    return [
        ConcordanceRow(a, b, "exact", "1") if exact else ConcordanceRow(a, b, "partial", "")
        for a, b, exact in one_to_one(links)
    ]


_NUMERIC_CODE = re.compile(r"\d[\d.]*")


def _is_section(code: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]", code))


def unsd_correspondence(path: Path, normalise: Callable[[str], str] = str) -> list[Link]:
    """UNSD table: from_code, from_partial, to_code, to_partial (1 marks a partial link)."""
    reader = csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig")))
    next(reader)
    links = []
    for row in reader:
        if len(row) < 4 or not row[0].strip() or not row[2].strip():
            continue
        a, b = normalise(row[0].strip()), normalise(row[2].strip())
        if _NUMERIC_CODE.fullmatch(a) and _NUMERIC_CODE.fullmatch(b):  # no sections, no "n/a"
            links.append((a, b, row[1].strip() == "0" and row[3].strip() == "0"))
    return one_to_one(links)


def nace21_to_nace2(correspondence_tsv: Path) -> list[Link]:
    """Eurostat NACE Rev. 2.1 – NACE Rev. 2 table (one row per pair, all levels, both ways)."""
    reader = csv.DictReader(
        io.StringIO(correspondence_tsv.read_text(encoding="utf-8-sig")), delimiter="\t"
    )
    links = []
    for row in reader:
        a, b = _clean(row["NACE21_Code"]), _clean(row["NACE2_Code"])
        if a and b and not (_is_section(a) or _is_section(b)):
            links.append((a, b, True))  # exact where one-to-one (decided by one_to_one)
    return one_to_one(links)


_NACE2_SECTIONS: tuple[tuple[str, int, int], ...] = (
    ("A", 1, 3), ("B", 5, 9), ("C", 10, 33), ("D", 35, 35), ("E", 36, 39), ("F", 41, 43),
    ("G", 45, 47), ("H", 49, 53), ("I", 55, 56), ("J", 58, 63), ("K", 64, 66), ("L", 68, 68),
    ("M", 69, 75), ("N", 77, 82), ("O", 84, 84), ("P", 85, 85), ("Q", 86, 88), ("R", 90, 93),
    ("S", 94, 96), ("T", 97, 98), ("U", 99, 99),
)  # fmt: skip


def nace2_codes(correspondence_tsv: Path) -> list[CodeRow]:
    """NACE Rev. 2 code list, read from the NACE2_Code / NACE2_Heading columns of Eurostat's
    NACE Rev. 2.1 - NACE Rev. 2 correspondence table (it lists every Rev. 2 section, division,
    group and class: 21 + 88 + 272 + 615). Notation as published: 47.64, 47.6, 47, G."""
    reader = csv.DictReader(
        io.StringIO(correspondence_tsv.read_text(encoding="utf-8-sig")), delimiter="\t"
    )
    titles: dict[str, str] = {}
    for row in reader:
        code = _clean(row["NACE2_Code"])
        if code:
            titles.setdefault(code, _clean(row["NACE2_Heading"]))

    def section_of(division: str) -> str:
        number = int(division)
        return next(s for s, lo, hi in _NACE2_SECTIONS if lo <= number <= hi)

    result = []
    for code, title in titles.items():
        if _is_section(code):
            result.append(CodeRow(code, title, 1, ""))
        elif re.fullmatch(r"\d{2}", code):
            result.append(CodeRow(code, title, 2, section_of(code)))
        elif re.fullmatch(r"\d{2}\.\d", code):
            result.append(CodeRow(code, title, 3, code[:2]))
        elif re.fullmatch(r"\d{2}\.\d{2}", code):
            result.append(CodeRow(code, title, 4, code[:4]))
    return sorted(result, key=lambda r: (r.level, r.code))


def hs2022_to_hs2017(correlation_xlsx: Path) -> list[Link]:
    """UNSD HS 2022 – HS 2017 correlation table; only '1:1' subheadings are exact."""
    wb = openpyxl.load_workbook(correlation_xlsx, read_only=True, data_only=True)
    sheet = next(ws for ws in wb.worksheets if "correlation" in ws.title.lower())
    links = []
    for row in sheet.iter_rows(values_only=True):
        a, b, relation = (_clean(c) for c in (*row[:3], "", "")[:3])
        if re.fullmatch(r"\d{6}", a) and re.fullmatch(r"\d{6}", b):
            links.append((a, b, relation == "1:1"))
    return one_to_one(links)


def hs_code(code: str) -> str:
    """UNSD writes HS subheadings as 0101.21; the HS code list uses 010121."""
    return code.replace(".", "")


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


def nace_notation(code: str) -> str:
    """UK SIC writes NACE Rev. 2 headings without the dot: 01, 011 → 01.1, 0111 → 01.11."""
    return code if len(code) <= 2 else f"{code[:2]}.{code[2:]}"


def _subclass_links(rows: list[CodeRow], target: Callable[[str], str]) -> list[Link]:
    """Level-5 sub-class → its class's target; exact only if it is the class's only sub-class."""
    children: dict[str, int] = defaultdict(int)
    for r in rows:
        if r.level == 5:
            children[r.parent] += 1
    return [(r.code, target(r.parent), children[r.parent] == 1) for r in rows if r.level == 5]


def uk_sic_to_nace2(uk: list[CodeRow]) -> list[Link]:
    """UK SIC 2007 is NACE Rev. 2 down to the 4-digit class, plus UK 5-digit sub-classes."""
    links = [(r.code, nace_notation(r.code), True) for r in uk if 2 <= r.level <= 4]
    return one_to_one(links + _subclass_links(uk, nace_notation))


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
