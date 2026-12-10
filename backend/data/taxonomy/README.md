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
| `nic_2008/codes.csv` | NIC 2008 (India), levels 1–4 | Derived from ISIC Rev. 4 (NIC 2008 levels 1–4 are identical to ISIC Rev. 4) | 766 |
| `nace_r2_1/codes.csv` | NACE Rev. 2.1 (EU) | Eurostat SDMX codelist `ESTAT/NACE_R2_1` (TSV); Eurostat notation such as `C1011` is converted to `10.11` | 1,047 |
| `uk_sic_2007/codes.csv` | UK SIC 2007, including 5-digit sub-classes | ONS: published UK SIC summary-of-structure worksheet (Open Government Licence v3.0) | 1,802 |
| `hs_2022/codes.csv` | HS 2022 (products): chapters, headings, subheadings | UN Comtrade reference file `H6.json` (HS text © World Customs Organization) | 6,939 |
| `concordances/` | Code-to-code links (`from_code, to_code, relation, weight`) | See below | |
| `raw/` | Original downloads (xlsx, txt, tsv, json) | Written by `fetch_taxonomy` | |
| `manifest.json` | Source URL, licence, retrieval time, SHA-256 and size of each raw file | Written by `fetch_taxonomy` | |

Each `codes.csv` has the columns `code, title, level, parent, description`.

### Concordances

| File | Links | Notes |
| --- | --- | --- |
| `naics_2022__isic_r4.csv` (and reverse `isic_r4__naics_2022.csv`) | 1,709 rows; 1,705 loaded | Census Bureau 2022 NAICS to ISIC Rev. 4 table; all links `partial`. A few rows point at codes not in the loaded lists and are skipped. |
| `nic_2008__isic_r4.csv` (and reverse) | 745 | Identity links (`exact`) for levels 1–4 |
| `uk_sic_2007__isic_r4.csv` | 88 | UK SIC 2007 divisions to ISIC Rev. 4 divisions (`exact`) |

## Not in git

- `raw/` is git-ignored: `fetch_taxonomy` downloads it again, and `manifest.json` holds the hashes.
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

- NIC 2008 national 5-digit sub-classes are published only in a MoSPI PDF and are not loaded yet;
  only levels 1–4 (derived from ISIC Rev. 4) are available.
- No official NACE Rev. 2.1 ↔ ISIC concordance is loaded yet.
