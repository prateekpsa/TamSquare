# Taxonomy files

Versioned code lists and concordance tables (CSV) for the six classification systems, built from
official downloads by `manage.py fetch_taxonomy` and loaded into `taxonomy_*` tables by
`manage.py load_taxonomy` (`database_schema.md` §3.2 and §6, note 5).

Download locations and licences are listed in `apps/taxonomy/sources.py`. `manifest.json` records,
for every raw file, its source URL, licence, retrieval time, SHA-256 and size, so a rebuild can be
checked against the files the CSVs were made from.

## Layout

| Folder | Holds | Comes from | Codes loaded |
| --- | --- | --- | --- |
| `naics_2022/codes.csv` | NAICS 2022, levels 2–6 digit, with descriptions | U.S. Census Bureau: `2-6 digit_2022_Codes.xlsx` and `2022_NAICS_Descriptions.xlsx` (public domain) | 2,125 |
| `isic_r4/codes.csv` | ISIC Rev. 4: sections, divisions, groups, classes | UN Statistics Division: `ISIC_Rev_4_english_structure.Txt` (reuse with attribution) | 766 |
| `nic_2008/codes.csv` | NIC 2008 (India): levels 1–4 plus the national 5-digit sub-classes (level 5) | Levels 1–4 derived from ISIC Rev. 4 (identical in NIC 2008); sub-classes parsed from MoSPI's NIC 2008 publication (PDF, Part II), see notes below | 2,067 (766 + 1,301) |
| `nace_r2_1/codes.csv` | NACE Rev. 2.1 (EU) | Eurostat SDMX codelist `ESTAT/NACE_R2_1` (TSV); Eurostat notation such as `C1011` is converted to `10.11` | 1,047 |
| `nace_r2/codes.csv` | NACE Rev. 2 (EU), the classification Eurostat structural business statistics use | The `NACE2_Code` / `NACE2_Heading` columns of Eurostat's NACE Rev. 2.1 – NACE Rev. 2 correspondence table (it lists all 21 sections, 88 divisions, 272 groups and 615 classes) | 996 |
| `uk_sic_2007/codes.csv` | UK SIC 2007, including 5-digit sub-classes | ONS: published UK SIC summary-of-structure worksheet (Open Government Licence v3.0) | 1,802 |
| `hs_2022/codes.csv` | HS 2022 (products): chapters, headings, subheadings | UN Comtrade reference file `H6.json` (HS text © World Customs Organization) | 6,939 |
| `concordances/` | Code-to-code links (`from_code, to_code, relation, weight`) | See below | |
| `raw/` | Original downloads (xlsx, txt, tsv, json) | Written by `fetch_taxonomy` | |
| `manifest.json` | Source URL, licence, retrieval time, SHA-256 and size of each raw file | Written by `fetch_taxonomy` | |

Each `codes.csv` has the columns `code, title, level, parent, description`.

### Concordances

Every file has the columns `from_code, to_code, relation, weight`. `exact` (weight `1`) means the
two codes cover the same activities; `partial` (no weight) means they overlap. The official
tables give no shares, so partial links carry no weight. A chained link (A → B → C through two
official tables) is `exact` only if every hop is exact and A and C correspond one-to-one; every
other chained link is `partial`. Sections (letters) are not linked.

| File (and reverse) | Links | Exact | How it is built |
| --- | --- | --- | --- |
| `naics_2022__isic_r4.csv` / `isic_r4__naics_2022.csv` | 1,709 each (1,705 loaded) | 63 forward, 0 reverse | Census Bureau 2022 NAICS to ISIC Rev. 4 table. Forward links are `exact` where the table flags no partial part and the NAICS code has a single ISIC target. Every reverse link is `partial`. A few rows point at codes that are not in the loaded lists and are skipped. |
| `nic_2008__isic_r4.csv` / `isic_r4__nic_2008.csv` | 2,046 each | 921 | Identity links for levels 2–4. Each NIC 5-digit sub-class links to its ISIC class: `exact` if it is the class's only sub-class, otherwise `partial`. |
| `nace_r2_1__nace_r2.csv` / `nace_r2__nace_r2_1.csv` | 1,550 each | 528 | The Eurostat NACE Rev. 2.1 – NACE Rev. 2 correspondence table itself (levels 2–4, sections skipped). `exact` only where the link is one-to-one at that level; every one-to-many or many-to-one link is `partial`. Rev. 2.1 renumbers classes: 2.1 47.63 (sporting equipment) links to Rev. 2 45.40, 47.64, 47.78, 47.89, 47.91 and 47.99, not to Rev. 2 47.63 (music and video recordings). Connectors for Rev. 2 sources use it (`apps/taxonomy/nace.py`). |
| `nace_r2_1__isic_r4.csv` / `isic_r4__nace_r2_1.csv` | 1,488 each | 329 | Chained: NACE Rev. 2.1 → NACE Rev. 2 (Eurostat correspondence table) → ISIC Rev. 4 (UNSD NACE Rev. 2–ISIC Rev. 4 table), levels 2–4. |
| `uk_sic_2007__isic_r4.csv` / `isic_r4__uk_sic_2007.csv` | 1,781 each | 882 | UK SIC 2007 is NACE Rev. 2 down to the 4-digit class (`fetch_taxonomy` checks that all 615 classes match). The chain is UK SIC → NACE Rev. 2 → ISIC Rev. 4 (UNSD table), covering divisions, groups and classes. Each 5-digit UK code links to its class's ISIC code, and is `exact` only where the class has no sub-division. |
| `uk_sic_2007__nace_r2_1.csv` / `nace_r2_1__uk_sic_2007.csv` | 2,850 each | 845 | Chained: UK SIC → NACE Rev. 2 → NACE Rev. 2.1 (Eurostat table, read in the Rev. 2 → Rev. 2.1 direction). |
| `hs_2022__isic_r4.csv` / `isic_r4__hs_2022.csv` | 6,789 each | 0 | Chained through UNSD tables: HS 2022 → HS 2017 (correlation table) → CPC Ver. 2.1 (CPC 2.1–HS 2017) → ISIC Rev. 4 (CPC 2.1–ISIC Rev. 4). There is no official direct HS 2022–ISIC Rev. 4 table, and WITS offers HS to ISIC Rev. 3 only. 5,612 of the 5,613 HS 2022 subheadings are linked. All links are `partial`, because an ISIC class produces many products. |

Sources of the correspondence tables (raw files, URLs and licences in `apps/taxonomy/sources.py`):

- Eurostat, NACE Rev. 2.1 – NACE Rev. 2 correspondence table: the TSV download from ShowVoc
  (`showvoc.op.europa.eu`, linked from the Eurostat NACE correspondence-tables page). Reuse
  with attribution.
- UNSD: `NACE2_ISIC4.txt`, `HS2022toHS2017ConversionAndCorrelationTables.xlsx`,
  `CPC21-HS2017.csv` and `cpc21-isic4.txt` under
  `https://unstats.un.org/unsd/classifications/Econ/tables/`. Reuse with attribution.
- MoSPI: NIC 2008 publication `nic_2008_17apr09.pdf`. No machine-readable official version was
  found. data.gov.in has none; dge.gov.in has a paginated HTML table but is not the publisher.

`CodeConcordance.source_url` stores the first official table of each chain
(`CONCORDANCE_SOURCES` in `sources.py`).

### NIC 2008 sub-classes

Part II of the MoSPI PDF lists 1,301 sub-classes. The publication's introduction says 1,304
sub-classes and 403 classes. Even so, every one of the 419 ISIC Rev. 4 classes except 6020 has
sub-classes listed in Part II, and no listed sub-class belongs to a class outside ISIC. Class 6020
(Television programming and broadcasting) has no sub-class in the PDF, so none is loaded. Ten
sub-classes are printed with a prefix that is no NIC class: 20203, 65020, 88230, 95494 and
96903–96908. Their codes are rebuilt from the class they are listed under (20303, 65200,
84230, 85494, 96093–96098), and their `description` records the code as printed. Titles are
taken as printed. The text is extracted with `pypdf`, so a wrapped title that crosses a page
break may be cut short.

**Licence:** MoSPI's website policy allows free reproduction only after permission has been
requested by e-mail. That permission has not been requested, so `nic_2008/` is git-ignored
(like `hs_2022/`) and rebuilt locally. If permission is granted, remove it from `.gitignore`.

## Not in git

- `raw/` is git-ignored: `fetch_taxonomy` downloads it again, and `manifest.json` holds the hashes.
- `nic_2008/` is git-ignored: the sub-class titles come from the MoSPI PDF (see the licence note above). `fetch_taxonomy` then `load_taxonomy` rebuild it.
- `hs_2022/` is git-ignored because the HS nomenclature text is WCO-copyrighted and the UN Comtrade
  reference-file licence has not been verified for redistribution. Rebuild it locally (below).

## Rebuild

From `backend/`:

```
py -3.12 -m uv run python manage.py fetch_taxonomy             # download raw files, rebuild CSVs
py -3.12 -m uv run python manage.py fetch_taxonomy --offline   # rebuild CSVs from raw/ only
py -3.12 -m uv run python manage.py load_taxonomy              # idempotent upsert into the database
py -3.12 -m uv run python manage.py embed_codes                # embeddings via local Ollama (nomic-embed-text)
```

`load_taxonomy --system <slug>` loads one system; `embed_codes` only processes codes that have no
embedding yet, so it can be stopped and re-run (`--force` recomputes all). Code search falls back
to keyword matching for codes without an embedding.

## Known gaps

- NIC 2008: sub-class 60200 (Television programming and broadcasting) is missing from the
  MoSPI PDF. The reuse permission for the sub-class titles is still pending (see above).
- HS 2022 ↔ ISIC Rev. 4 is chained through HS 2017 and CPC Ver. 2.1, not taken from a direct
  official table, so every link is `partial`. CPC Ver. 3.0 is aligned with HS 2022, but its
  published correspondences lead to ISIC Rev. 5, which we do not load.
- NACE Rev. 2.1 is aligned with ISIC Rev. 5. Its links to ISIC Rev. 4 go through NACE Rev. 2,
  and links split by the 2.1 revision are `partial`.
- No concordance gives weights (shares), so partial links cannot apportion a market value.
- NAICS 2022 ↔ NACE Rev. 2.1, NAICS ↔ UK SIC and NIC ↔ NACE/UK SIC have no direct files.
  Go through ISIC Rev. 4 (two hops) if you need them.
