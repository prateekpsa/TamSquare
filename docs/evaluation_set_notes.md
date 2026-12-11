# Evaluation set notes

Status: Draft · 11 Dec 2026 · Companion to `backend/data/benchmarks/cases.csv` and `backend/data/benchmarks/README.md`.

## 1. What is in the set

`cases.csv` has **13 cases with a verified published figure**, out of the 30 to 50 the build plan targets. Each figure was read on 11 Dec 2026 from a page that was actually opened; the URL in `reference_url` is that page. Nothing was estimated, converted or rescaled by me, except the unit conversion shown below.

The first seven columns are the template's (`database_schema.md` §3.9). Six columns were added after them, so the publisher, year and exact units are recorded without changing the first seven:

| Added column | Meaning |
| --- | --- |
| `reference_publisher` | Who published the figure (and who reported it, for secondary sources) |
| `reference_year` | The year or financial year the figure describes (not the publication year, which is in `period_note`) |
| `units_as_published` | The figure exactly as the source writes it |
| `range_basis` | `point` for every row: the source gives one value |
| `source_type` | `government`, `industry_body`, `trade_association`, `commercial_research`, or the same with `_via_press` when only a press report of the source was opened |
| `period_note` | Publication date, scope limits, and anything that changes how to read the figure |

Conversions: "Rs 5,69,487 crores" is written as 5,694,870,000,000 INR (1 crore = 10 million, so 569,487 x 10,000,000). All other figures are written as published, in full units (for example 6.1bn as 6,100,000,000).

**Why low equals high.** Every source gives a single value, and `range_basis` says so. Putting an invented band around it would be making up a number. The README promises a "reference range", but a range needs a rule, for example "within a factor of 1.5" or "within 25 percent of the reference". That is a policy decision for a person; none has been chosen. Until one is, `within_range` can only be judged against an agreed tolerance outside this file. The spread between publishers on one market is large (for example, 2024 global veterinary software is USD 1.44 billion from one publisher and the practice-management segment USD 319 million to USD 818 million from others, per search summaries only), so the tolerance matters.

Nothing in the code reads `cases.csv` yet. `manage.py run_evaluation` reads `questions.csv` (columns `id, question, geography, ...`), and there is no `evaluation` app or `BenchmarkCase` model in `INSTALLED_APPS`. The `question` texts in `cases.csv` are written to match each reference's scope and year exactly (the README rule), so they differ from the questions in `questions.csv`.

## 2. The 13 verified cases

| Region | Case (`name`) | Type | Figure | Publisher | Notes |
| --- | --- | --- | --- | --- | --- |
| US | `us_pet_food_treats_2025` | B2C | USD 68.3 bn, 2025 actual | APPA | Trade association survey figure |
| US | `us_vet_care_product_sales_2025` | B2C | USD 41.0 bn, 2025 actual | APPA | Page note: a Packaged Facts number derived from industry relationships and Simmons research; weaker than the pet food figure |
| US | `us_trucking_freight_revenue_2024` | B2B | USD 906 bn, 2024 | American Trucking Associations | "Gross freight revenues (primary shipments only)"; rounded to the nearest billion; the page names no underlying source |
| UK | `gb_branded_coffee_shops_2025` | B2C | GBP 6.1 bn | World Coffee Portal (Allegra), Project Cafe UK 2025 | Branded outlets only (11,456); the page says "over the last 12 months" without naming the period; published 30 Jan 2025 |
| UK | `gb_cyber_security_sector_revenue_2024_25` | B2B | GBP 14.7 bn | DSIT (research by Ipsos, Perspective Economics) | Estimate; published 12 May 2026; financial year 2024/25 is the modal year; the prior study said GBP 13.2 bn |
| UK | `gb_legal_services_revenue_2024` | B2B | GBP 52.3 bn | TheCityUK | Published 9 Dec 2025; sector revenue, up 11% |
| UK | `gb_video_games_consumer_spend_2024` | B2C | GBP 7.6 bn | Ukie, via PocketGamer.biz | Secondary source (the Ukie report was not opened); rounded to GBP 0.1 bn |
| EU | `de_bicycles_ebikes_revenue_2024` | B2C | more than EUR 6.33 bn | ZIV | Germany; 2023 was EUR 7.06 bn; "more than" means the true value is at or above the recorded one |
| EU | `de_machine_tool_production_2024` | B2B | around EUR 14.8 bn | VDW | Germany; an Oxford Economics estimate in a 20 Jan 2025 press release; production value, not demand |
| EU | `eu_europe_pet_food_sales_2024` | B2C | EUR 29.4 bn | FEDIAF | **Europe, not the EU**: 41 of the 48 Council of Europe members; published June 2026 |
| India | `in_food_services_industry_fy24` | B2C | INR 5,694,870,000,000 (Rs 5,69,487 crore) | NRAI, via Restaurant India | Secondary source (the NRAI report was not opened); financial year April 2023 to March 2024 |
| India | `in_agricultural_tractors_2025` | B2B | USD 7.92 bn, 2025 | Mordor Intelligence | One commercial estimate, value terms; publication date not on the fetched page |
| India | `in_tech_industry_revenue_fy24` | B2B | USD 254 bn headline (about 253.9 bn in the text) | Nasscom, via YourStory | Secondary source and a projection made on 16 Feb 2024, before the year ended; hardware inclusion not stated on the page |

Balance: US 3, UK 4, EU 3 (Germany 2, Europe-wide 1), India 3. B2B 6, B2C 7. It is weighted to large, well-defined sectors; **there are no niche markets** in the verified set, because niche figures are rarely published. This does not test the niche-code path.

## 3. Cautions for anyone using these cases

1. **Most references are industry bodies or commercial publishers, not independent official statistics.** Their figures are real and published, but they are not audited, and several define the market in their own way (production value, branded outlets only, revenue rather than demand).
2. **Three rows rely on a press report of the source** (`gb_video_games...`, `in_food_services...`, `in_tech_industry...`; `source_type` ends `_via_press`). Confirm them against the original report before a formal evaluation.
3. **Scope is part of the answer.** Each `question` states the scope of its reference. An estimate built for a different scope (for example total German bicycle demand rather than revenue from bicycles and e-bikes sold) is not comparable.
4. **Years differ from the 2026 target** used in `questions.csv`. These references cover 2024, 2025 or a financial year already past. The agent's target year must be set to the case's year when running them.
5. A single published value from one source is not ground truth. Two cases (`de_machine_tool_production_2024`, `in_tech_industry_revenue_fy24`) are estimates or projections by their publishers.
6. The README says a person must review each row before it judges accuracy. That review has not happened.

## 4. Cases not filled, and why

These were looked for and **left out** because no figure with an opened page met the rule (exact scope and year, real URL). No number was guessed.

| Wanted (from `questions.csv` or the template) | Result |
| --- | --- |
| `us_vet_pm_software`: US veterinary practice-management software | Only global figures were found (search summaries: Wissen Research USD 818 million for 2024, Technavio USD 319 million for the segment, MarketsandMarkets USD 1.44 billion for all veterinary software). None was US-specific and none was opened. Left blank. |
| US official receipts for NAICS 541940, 621210, 722511 from the Economic Census | `api.census.gov` returned a "Missing Key" page without an API key, and `data.census.gov` tables were not fetched. Left blank. These would also be circular, because the tool uses the same Census data as an input. |
| `us_restaurant_pos`, `us_dental_imaging` | No published niche figure found. |
| US restaurant industry sales 2025 | The National Restaurant Association press release (6 Feb 2025, opened) forecasts USD 1.5 trillion. A search summary says its 2026 report gives USD 1.4 trillion for 2025 actual, but the 2026 PDF could not be read (binary), so the revision is unconfirmed. Not included, because the opened figure is a forecast that appears to have been revised. |
| `gb_accounting_software`, UK pet food | No authoritative figure found. Search results gave only commercial USD figures of unclear scope, or a Statista figure whose scope was ambiguous. |
| `gb_coffee_shops` (all licensed and unlicensed cafes) | Only the branded-outlet market was found (included above). The Project Cafe UK 2024 edition (GBP 5.3 bn, published 25 Jan 2024, opened) is a second year of the same series; it was not added because the page does not state the period the figure covers. |
| `in_clinic_software` | No published figure found. |
| `in_tractors` in INR | Mordor gives USD (included above); no INR figure found. |
| `de_bicycles` in the 2026 question's year | ZIV's figure is for 2024 (included above). |
| `fr_es_solar_installation` | No search done for a verified France and Spain turnover figure. |
| Second sources for a true range | Not collected. Tractors for India had other figures in search summaries (a Mordor 2024 value near USD 7.4 billion, a Ken Research value of USD 8.7 billion, which would imply a spread), but none was opened. |
| Opened but blocked or unreadable | `videogameschronicle.com` (redirected to a corporate block page, not followed); `nasscom.in` publication page (HTTP 406); VDW `pm_ae_2024_2025-03-04_eng.pdf` and the National Restaurant Association 2026 report PDF (compressed binary, no text). The VDW figure used was read from `vdw.de` instead. A later VDW key-figures sheet (search summary only, not opened) reports a revised 2024 value of EUR 14.795 billion. |

## 5. Next steps

1. A person reviews each row against its page, and confirms the tolerance for "within range". Decided 11 Dec 2026: the tool's base value must lie within a factor of two of the published value (`[value / 2, value x 2]`); the log10 error and whether the tool's low-to-high range overlaps the published value are reported alongside.
2. Add niche and mid-sized cases with a second source each (the Census Economic Census with an API key, Eurostat structural business statistics, ONS, India's Annual Survey of Industries) once the circularity question is settled: the tool already uses these sources as inputs, so they test grounding rather than accuracy.
3. Write the loader (a `BenchmarkCase` model per `database_schema.md` §3.9, plus a command beside `run_evaluation`) that maps the six extra columns or ignores them.
4. Re-verify each URL before a release: pages move, and several of these publishers revise earlier years.
