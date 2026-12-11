"""Correspondence-table builders and chaining on tiny inputs (no network)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import openpyxl
from django.core.management import call_command

from apps.taxonomy.builders import (
    CodeRow,
    ConcordanceRow,
    compose,
    concordance_rows,
    hs2022_to_hs2017,
    hs_code,
    nace2_codes,
    nace21_to_nace2,
    nic_from_isic,
    nic_subclasses,
    nic_to_isic,
    reverse_links,
    uk_sic_to_nace2,
    unsd_correspondence,
    write_codes,
    write_concordance,
)
from apps.taxonomy.models import CodeConcordance
from apps.taxonomy.sources import CONCORDANCE_SOURCES

NIC_TEXT = """Part-II
Detailed Structure
{NIC-2008}
Group Class Sub-
class
Description
DiviSion 01 : Crop anD animal proDuCtion
011 Growing of non-perennial crops
0111 Growing of cereals (except rice), leguminous crops and oil seeds
This class excludes:
- growing of maize for fodder, see 0119
01111 Growing of wheat
01114 Growing of pulses (dal) and other leguminous crops such as peas and beans,
not used as oilseeds
26
Group Class Sub-
class
Description
0114 Growing of sugar cane
01140 Growing of sugar cane
DiviSion 65 : inSuranCe
652 reinsurance
6520
This class includes assuming all or part of the risk, see
6530
65020 Reinsurance
Part-III
Concordance Tables
0111 0111(p)
"""


def test_nic_subclasses_wrap_titles_and_fix_misprints() -> None:
    rows = nic_subclasses(NIC_TEXT, classes={"0111", "0114", "6520", "6530"})
    assert [(r.code, r.parent) for r in rows] == [
        ("01111", "0111"),
        ("01114", "0111"),
        ("01140", "0114"),
        ("65200", "6520"),  # printed 65020; 6502 is no class, so rebuilt from class 6520
    ]
    by_code = {r.code: r for r in rows}
    assert by_code["01114"].title.endswith("peas and beans, not used as oilseeds")
    assert by_code["01111"].title == "Growing of wheat"
    assert "Printed as 65020" in by_code["65200"].description
    assert all(r.level == 5 for r in rows)


def test_nic_levels_and_links() -> None:
    isic = [
        CodeRow("01", "Crops", 2, "A"),
        CodeRow("011", "Non-perennial", 3, "01"),
        CodeRow("0111", "Cereals", 4, "011"),
        CodeRow("0114", "Sugar cane", 4, "011"),
    ]
    subs = [
        CodeRow("01111", "Wheat", 5, "0111"),
        CodeRow("01112", "Millets", 5, "0111"),
        CodeRow("01140", "Sugar cane", 5, "0114"),
        CodeRow("99999", "Orphan", 5, "9999"),
    ]
    nic = nic_from_isic(isic, subs)
    assert [r.code for r in nic if r.level == 5] == ["01111", "01112", "01140"]
    rows = {(r.from_code, r.to_code): r for r in concordance_rows(nic_to_isic(nic))}
    assert rows[("0111", "0111")] == ConcordanceRow("0111", "0111", "exact", "1")
    assert rows[("01140", "0114")].relation == "exact"  # the class's only sub-class
    assert rows[("01111", "0111")] == ConcordanceRow("01111", "0111", "partial", "")
    back = {(a, b): e for a, b, e in reverse_links(nic_to_isic(nic))}
    assert back[("0111", "0111")] and back[("0114", "01140")] and not back[("0111", "01112")]


def test_unsd_table_flags_sections_and_normalising(tmp_path: Path) -> None:
    path = tmp_path / "t.txt"
    path.write_text(
        '"From","FromPart","To","ToPart"\n'
        '"A",0,"A",0\n'
        '"0101.21",0,"02131",1\n'
        '"0101.30",0,"02132",0\n'
        '"0101.90",0,"n/a",0\n',
        encoding="utf-8",
    )
    assert unsd_correspondence(path, hs_code) == [
        ("010121", "02131", False),
        ("010130", "02132", True),
    ]


def test_nace21_table_is_exact_only_when_one_to_one(tmp_path: Path) -> None:
    path = tmp_path / "nace.tsv"
    head = "NACE21_Code\tLEVEL\tNACE21_Heading\tNACE2_Code\tNACE2_Heading\tOther\n"
    body = [
        ("A", "A"),
        ("01.11", "01.11"),
        ("01.13", "01.13"),
        ("01.13", "01.19"),
        ("01.19", "01.19"),
    ]
    path.write_text(
        head + "".join(f'"{a}"\t"4"\t"x"\t"{b}"\t"y"\t"z"\n' for a, b in body), encoding="utf-8"
    )
    assert nace21_to_nace2(path) == [
        ("01.11", "01.11", True),
        ("01.13", "01.13", False),
        ("01.13", "01.19", False),
        ("01.19", "01.19", False),  # 01.19 in NACE Rev. 2 also feeds 01.13 in Rev. 2.1
    ]


def test_hs_correlations_sheet(tmp_path: Path) -> None:
    wb = openpyxl.Workbook()
    assert wb.active is not None
    wb.active.title = "HS2022-HS2017 Conversions"
    sheet = wb.create_sheet("HS2022-HS2017 Correlations")
    for row in (
        ("Between", None, None),
        ("HS2022", "HS2017", "Relationship"),
        ("010121", "010121", "1:1"),
        ("030111", "030111", "n:1"),
        ("030119", "030111", "n:1"),
    ):
        sheet.append(row)
    path = tmp_path / "hs.xlsx"
    wb.save(path)
    assert hs2022_to_hs2017(path) == [
        ("010121", "010121", True),
        ("030111", "030111", False),
        ("030119", "030111", False),
    ]


def test_chaining_is_exact_only_if_every_hop_is() -> None:
    hs_hs = [("010121", "010121", True), ("010122", "010121", True)]
    hs_cpc = [("010121", "02131", True)]
    cpc_isic = [("02131", "0143", True)]
    assert compose(hs_hs, hs_cpc, cpc_isic) == [
        ("010121", "0143", False),  # two HS 2022 codes share the HS 2017 code: not one-to-one
        ("010122", "0143", False),
    ]
    assert compose([("a", "b", True)], [("b", "c", True)]) == [("a", "c", True)]
    assert compose([("a", "b", True)], [("b", "c", False)]) == [("a", "c", False)]
    assert compose([("a", "x", True)], [("b", "c", True)]) == []


def test_uk_sic_links_to_nace_and_isic() -> None:
    uk = [
        CodeRow("01", "Crops", 2, "A"),
        CodeRow("011", "Non-perennial", 3, "01"),
        CodeRow("0111", "Cereals", 4, "011"),
        CodeRow("01110", "Cereals", 5, "0111"),
        CodeRow("0141", "Dairy", 4, "014"),
        CodeRow("01410", "Dairy", 5, "0141"),
        CodeRow("0162", "Animal support", 4, "016"),
        CodeRow("01621", "Farm animal boarding", 5, "0162"),
        CodeRow("01629", "Other", 5, "0162"),
    ]
    uk_nace2 = uk_sic_to_nace2(uk)
    assert ("011", "01.1", True) in uk_nace2 and ("0111", "01.11", True) in uk_nace2
    nace2_isic = [
        ("01", "01", True),
        ("01.1", "011", True),
        ("01.11", "0111", True),
        ("01.41", "0141", False),  # ISIC 0141 also covers NACE 01.42
        ("01.62", "0162", True),
    ]
    links = concordance_rows(compose(uk_nace2, nace2_isic))
    rows = {(r.from_code, r.to_code): r.relation for r in links}
    assert rows[("0111", "0111")] == "exact" and rows[("01110", "0111")] == "exact"
    assert rows[("0141", "0141")] == "partial" and rows[("01410", "0141")] == "partial"
    assert rows[("0162", "0162")] == "exact" and rows[("01621", "0162")] == "partial"
    nace21_nace2 = [("01.11", "01.11", True), ("01.62", "01.62", False), ("01.63", "01.62", False)]
    uk_nace = compose(uk_nace2, reverse_links(nace21_nace2))
    assert ("0111", "01.11", True) in uk_nace and ("01629", "01.63", False) in uk_nace


def test_loader_records_the_concordance_source(db: None, tmp_path: Path, settings: Any) -> None:
    root = tmp_path / "taxonomy"
    write_codes(root / "nace_r2_1" / "codes.csv", [CodeRow("01.11", "Cereals", 4, "")])
    write_codes(root / "isic_r4" / "codes.csv", [CodeRow("0111", "Cereals", 4, "")])
    write_concordance(
        root / "concordances" / "nace_r2_1__isic_r4.csv",
        concordance_rows([("01.11", "0111", True)]),
    )
    settings.TAXONOMY_DATA_DIR = root
    call_command("load_taxonomy", "--system", "nace_r2_1", "--system", "isic_r4", verbosity=0)
    link = CodeConcordance.objects.get()
    assert (link.relation, link.weight) == ("exact", 1)
    assert link.source_url == CONCORDANCE_SOURCES["nace_r2_1__isic_r4"]


NACE_CORRESPONDENCE = (
    "NACE21_Code\tLEVEL\tNACE21_Heading\tNACE2_Code\tNACE2_Heading\tCommon_Content\t"
    "NumberOfCorresponding_NACE2\tTypeOfMapping\tTypeOfCorrespondence\n"
    '"G"\t"1"\t"WHOLESALE"\t"G"\t"WHOLESALE AND RETAIL TRADE"\t\t"1"\t"x"\t"1:1"\n'
    '"47"\t"2"\t"Retail"\t"47"\t"Retail trade"\t\t"1"\t"x"\t"1:1"\n'
    '"47.6"\t"3"\t"Cultural"\t"47.6"\t"Retail sale of cultural and recreation goods"\t'
    '\t"1"\t"x"\t"1:1"\n'
    '"47.63"\t"4"\t"Retail sale of sporting equipment"\t"47.64"\t'
    '"Retail sale of sporting equipment in specialised stores"\t"c"\t"2"\t"x"\t"80:69"\n'
    '"47.63"\t"4"\t"Retail sale of sporting equipment"\t"47.91"\t'
    '"Retail sale via mail order houses or via Internet"\t"c"\t"2"\t"x"\t"80:69"\n'
    '"47.69"\t"4"\t"Cultural n.e.c."\t"47.63"\t"Retail sale of music and video recordings"\t'
    '"c"\t"1"\t"x"\t"80:69"\n'
    '"62.10"\t"4"\t"Computer programming"\t"62.01"\t"Computer programming activities"\t'
    '\t"1"\t"x"\t"1:1"\n'
    '"63.99"\t"4"\t"New class"\t\t\t\t"0"\t"x"\t"1:0"\n'
)


def test_nace_rev2_code_list_and_the_47_63_example(tmp_path: Path) -> None:
    table = tmp_path / "nace.tsv"
    table.write_text(NACE_CORRESPONDENCE, encoding="utf-8")

    codes = {r.code: r for r in nace2_codes(table)}
    assert (codes["G"].level, codes["G"].parent) == (1, "")
    assert (codes["47"].level, codes["47"].parent) == (2, "G")
    assert (codes["47.6"].level, codes["47.6"].parent) == (3, "47")
    assert (codes["47.64"].level, codes["47.64"].parent) == (4, "47.6")
    assert codes["47.64"].title == "Retail sale of sporting equipment in specialised stores"
    # Rev. 2 47.63 is music and video, not sporting equipment
    assert codes["47.63"].title == "Retail sale of music and video recordings"

    links = {(a, b): exact for a, b, exact in nace21_to_nace2(table)}
    assert (links["47.63", "47.64"], links["47.63", "47.91"]) == (False, False)  # one-to-many
    assert ("47.63", "47.63") not in links  # 2.1 47.63 does NOT correspond to Rev. 2 47.63
    assert links["47.69", "47.63"] is True  # in this small table: one-to-one
    assert links["62.10", "62.01"] is True
    rows = {(r.from_code, r.to_code): r.relation for r in concordance_rows(nace21_to_nace2(table))}
    assert rows["47.63", "47.64"] == "partial" and rows["62.10", "62.01"] == "exact"
