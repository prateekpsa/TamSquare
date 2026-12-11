# Accuracy plan — TamSquare

Status: Draft · 11 Dec 2026 · companion to `build_plan.md` (Phase 2b) and AD-15 (`adr/0015-monte-carlo-ranges-and-calibration.md`)

TamSquare traces every number to a source, but nobody has measured whether the numbers are right. This plan sets out how to measure that, and then how to improve it using free data and better methods. It is based on a review of the codebase and of how paid data providers and AI market-research products work (sources are linked in §2 and §5).

Work is split into four stages, and each stage ends with a benchmark run (§6). Stage 1 is built but its exit check is not met: see §9 for what was built, what was not, and what is still needed.

---

## 1. Why this plan exists

The Phase 2 gate checks traceability: 108 of 108 displayed numbers resolve to ledger records and no tier D value sets a central value. It does not check accuracy. `build_plan.md` says so directly: "Accuracy of the numbers is not part of the gate and is still weak."

The last full run against Copilot's independent figures (`docs/evaluation_copilot_comparison.md`, `build_plan.md` Phase 2) shows the size of the problem. Four of Copilot's figures are themselves low-confidence guesses, so these are signals, not ground truth:

| Question | TamSquare base | Comparison figure | Likely cause |
| --- | --- | --- | --- |
| UK accounting software | GBP 51M | GBP 500M | Single supply-side method, weight 1.0, so no cross-check; the software-publishing seller code was never selected; range is exactly 0.5× to 2× around the base |
| Pet food | USD 119B | USD 70B | Per-household spend applied to a head count; top-down is an unanchored prior |
| FR+ES solar installation | EUR 13.8B | EUR 2.0B | Not yet diagnosed; range 4.3B–42.8B |
| Restaurant POS | USD 1.12B | USD 1.6B | Supply-side value of USD 221.82B was given weight 0 |
| Germany bicycles | EUR 6.68B | EUR 6.3B | Close, but a published figure of EUR 5.16K (a unit error) shows there is no unit-scale check |

Most results are graded D with very wide ranges. The gate was designed to prove the pipeline is honest. This plan is about making it accurate.

## 2. What professional providers do differently

The table summarises the research done on 11 Dec 2026. Items marked "unverified" came from search snippets or vendor claims.

### Paid data providers

| Provider | Where the numbers come from | Why it is more reliable |
| --- | --- | --- |
| NielsenIQ, Circana (retail) | Scanner data from stores covering about 90% of sales, plus household panels calibrated against that data | Measured sales rather than modelled ones |
| Gartner, IDC (technology) | Vendor surveys and briefings, filings, distributor sell-through data. Each vendor's revenue is estimated per segment, then summed | Company-by-company build-up under strict written definitions. IDC treats share gaps of 1% or less as a tie, so the error band is stated |
| IBISWorld | Anchored to national statistics (US Economic Census, Eurostat, Statistics Canada, ABS). Gaps filled by summing top-company revenue plus a share for small firms | Totals tie back to official statistics; growth rates are spliced when a series breaks, so history stays consistent |
| Euromonitor | Analysts in-country (store audits, trade interviews), e-receipts, scraped product listings | Many independent sources; per-person spend compared across countries |
| PitchBook, Crunchbase | Crawlers over filings and news, regular contact with companies, human verification | Large in-house verification team |
| Grand View, MarketsandMarkets, Mordor (report mills) | Paid databases, some expert calls, top-down plus bottom-up | Often not more accurate. Published estimates for one wearables market range from USD 3B to USD 1.6T (unverified, snippet only), mostly because firms define the market differently |

What makes their numbers better, in order of importance for us:

1. Primary measurement (scanners, panels, briefings). We cannot copy this for free.
2. Strict written market definitions (vendor revenue or end-user spend, whether services count, base year, currency).
3. Company-by-company build-up, checked against filings.
4. Totals reconciled to official statistics.
5. Analyst review before release.

None of these providers publishes a record of how far its numbers were from the real values.

### How AI research products are built

| Practice | Examples |
| --- | --- |
| Answer only from curated or licensed content, not the open web | AlphaSense, Statista Research AI, AskGartner, PitchBook |
| Numbers are fetched by a tool from structured data; the model never writes them | S&P Kensho (LLM-ready API) |
| Citation at snippet or cell level | AlphaSense, Hebbia |
| Task split into sub-agents that are tested separately | Hebbia (reports plain retrieval failed on 84% of queries; vendor figure, unverified) |
| Human review before release | Bloomberg, PitchBook, Klue, Crayon |

General deep-research agents show the failures to expect. OpenAI Deep Research reported an alternative-meat market of USD 7.2B from a poor source when the report it said it read gave USD 6.4B (FutureSearch, Feb 2025). It also reported Japan's smartphone iOS/Android split almost reversed (Benedict Evans, Feb 2025).

### Research on language-model estimates

| Finding | Source | What it means for us |
| --- | --- | --- |
| Nominal 99% ranges from LLMs contain the true value about 65% of the time; split-conformal calibration against known answers restores coverage | arXiv 2510.26995 | Our ranges need calibrating, and that needs a scored test set |
| About 91% of error on Fermi-style questions is a fixed bias per question, so repeated sampling of one model barely helps | arXiv 2611.16315 (abstract only read) | Do not rely on several calls to the same model |
| An ensemble of 12 different models matched a crowd of 925 people | arXiv 2402.19379 | Mix model families and take the median |
| Retrieval plus several forecasts combined with a trimmed mean is close to, but behind, a human crowd | arXiv 2402.18563 | Aggregation helps; do not expect parity |

No commercial product publishes an accuracy test for market sizing.

## 3. Where TamSquare stands

### Strengths to keep

- Official statistics first: Census, BEA, BLS, Eurostat, OECD, ILOSTAT, UNdata, World Bank, Data Commons, UN Comtrade, MoSPI, data.gov.in, Companies House (`agent/nodes/fetch_official.py`).
- Every web figure must appear in its quote, and the quote in the page (`evidence/validate.py`).
- Lineage recomputes every number from its inputs (`calc/lineage.py`).
- The proposer never sees published sizes; back-solved shares are rejected (`agent/nodes/propose_assumptions.py`).
- Tier D evidence can never set a central value.

### Gaps

| # | Gap | Evidence |
| --- | --- | --- |
| 1 | Accuracy is never scored. `cases.csv` (13 reference figures) has no reader, and `run_evaluation` does not compute error | `run_evaluation.py` reads `questions.csv` only |
| 2 | Most multipliers are LLM guesses. Niche share, adoption, spend per buyer and segment shares have no measured anchor | `propose_assumptions.py`; unanchored priors are widened to at least 3× and capped at tier C |
| 3 | Ranges come from interval arithmetic, which multiplies every low together and every high together. Four assumptions each 3× wide give an 81× range, which is why most results are grade D | `calc/ranges.py:62-76` |
| 4 | A seeded Monte Carlo function exists but nothing outside tests calls it | `calc/ranges.py:142`; only caller is `calc/tests/test_ranges.py:64` |
| 5 | No company-by-company method. The EDGAR connector exists but the agent never queries it, because nothing finds a company's CIK | `sources/connectors/sec_edgar.py`; `binding.py:668-672` fallback never runs |
| 6 | Free sources that anchor shares are not connected: Census product lines, BLS Consumer Expenditure Survey, BEA input-output and PCE, AIES | `sources/registry.py` |
| 7 | Published figures carry no structured scope (vendor revenue or end-user spend, services included) | `Fact`, `MarketSpec` and `ExtractedFigure` have no such field |
| 8 | No cross-country check | No such method in `calc/formulas/tam.py` |
| 9 | Assumptions come from one model. Several models are only a fallback chain | `agent/llm/gateway.py` |
| 10 | No sensitivity view: users cannot see which assumption moves the result most | Nothing in `calc/` or the frontend |
| 11 | No cache for search results or official responses, so identical runs can differ and cost credits | `evidence/search.py` |

What we cannot match for free is primary data: scanner panels, vendor briefings and consumer surveys. For niche B2B software the realistic ceiling is probably results within a factor of two of the real value. That is a working assumption to test with the benchmark, not a promise.

## 4. Workstreams

Sizes are rough: S is a day or two, M about a week, L more than a week, for one developer. Each workstream names the code it touches, what to reuse, and its tests. Details that depend on an API's behaviour are marked "check" and must be confirmed against the live documentation before building.

### 0. Quick fixes from the Phase 2 follow-ups (S–M)

Take these from `build_plan.md` Phase 2 open items. Run the benchmark (workstream A) before and after.

- Scale a worldwide published figure to the target country using the country's share of world GDP or consumption from ledger facts, as a traced node, and use it as tier C evidence (follow-up 1).
- Add a deterministic unit-scale check for extracted figures, so a value like EUR 5.16K for the German bicycle market is rejected.
- Add a deterministic check that a per-household spend is not multiplied by a head count (follow-up 2).
- Fix the UK accounting code selection so the software-publishing seller code is considered (`map_codes` prompt and code hints).
- Down-weight methods built only on unanchored priors in triangulation (follow-up 6).

### A. Accuracy benchmark (M) — build first

Everything else is judged against this.

- Move the create-estimate-and-run loop from `agent/management/commands/run_evaluation.py` into a shared helper (`agent/evaluation.py`) so both commands use it.
- New management command `run_accuracy` that reads `backend/data/benchmarks/cases.csv` and for each reviewed case runs the graph with the case's target year, then scores:
  - within a factor of two: base value in `[published / 2, published × 2]` (the rule already decided in `backend/data/benchmarks/README.md`);
  - log10 error: `log10(base / published)`;
  - range overlap: the low-to-high range contains the published value;
  - P10–P90 coverage once workstream B exists.
- Report aggregates: median absolute log10 error, share within ×2 and coverage, split by geography, B2B or B2C, and grade. Write JSON and a markdown summary to `backend/data/benchmarks/results/`.
- Add `cases.csv` columns: `target_year`, `geography`, `buyer_type`, `circular_with`, `reviewed_by`, `reviewed_on`. `circular_with` names an official source that is also an input to the estimate (see `docs/evaluation_set_notes.md` §5.2), and those cases are scored separately. Rows without `reviewed_on` are skipped unless `--include-unreviewed` is given.
- Grow the set from 13 to about 50 cases. The agent may draft candidates with source URLs, but a person reviews each row. Add niche B2B cases and more India cases; the current set has no niche markets.
- Tests: scoring functions (pure, with hypothesis property tests), loader validation.
- Reuse: the scoring rule in `backend/data/benchmarks/README.md`; `lineage_metrics` in `run_evaluation.py`.

### B. Monte Carlo ranges and calibration (L) — see AD-15

- New `calc/montecarlo.py`. For each method, run one seeded Monte Carlo pass over its leaf inputs (find them with `_assumptions_used` in `calc/pipeline.py`). Reuse `monte_carlo()` in `calc/ranges.py:142`, which draws each input from a triangular distribution and returns P10, P50 and P90.
- `monte_carlo()` needs functions that work on arrays. Add an optional `array_fn` to `Formula` in `calc/formulas/registry.py` for the TAM, SAM and SOM formulas. A property test must check `array_fn` against `fn` on the corner values.
- Blend methods as a mixture of their samples, weighted by the existing triangulation weights.
- Keep the interval `Range` as the bounds. `calc/lineage.py:69-71` and `pipeline._central_node` (`calc/pipeline.py:430`) require stored nodes to equal what `formula.fn` recomputes, so Monte Carlo is stored as a separate result and lineage re-runs it from the stored seed.
- New columns on `MethodRun` and `EstimateResult`: `p10`, `p50`, `p90`, `mc_seed`, `mc_samples` (migration).
- Calibration:
  - New command `calibrate_ranges` learns a widening factor on the log scale from the latest `run_accuracy` output using split-conformal prediction. Start with one global factor; use buckets only once there are more than 50 cases.
  - The factor is stored in `backend/data/benchmarks/calibration.json` with a version and the benchmark run it came from.
  - Apply it as a new `blend.v3` formula after `blend_range` in `triangulate()` (`calc/triangulate.py:189`), configured in `CALC_TRIANGULATION`.
  - Report coverage with leave-one-out so the factor is not scored on its own training cases.
- API (additive, `api_contracts.md` §13): the displayed `range` becomes the calibrated P10–P90, and a new `bounds` object keeps the interval range. Excel `TAM.RANGE` follows `range`. This change of meaning is recorded in AD-15.
- Tests: hypothesis properties (P50 inside the bounds, identical results for a given seed), lineage recomputation, a golden-file test for one formula.

### C. Company build-up method `company_buildup` (L)

This is the method Gartner and IBISWorld use, and it suits concentrated markets.

- Find companies: the LLM proposes candidates from evidence pages; the agent then resolves each to identifiers: a CIK from SEC `company_tickers.json`, a UK company number from Companies House search, an LEI from GLEIF, a Wikidata QID. This sets `SeriesQuery.entity_id`, which exists but is never filled today.
- Revenue sources:
  - Change `sec_edgar.py` from the `companyconcept` endpoint to `companyfacts`, which returns all concepts in one call.
  - Add Companies House accounts (turnover) to `companies_house.py`, which today fetches only the count of companies by SIC code. Check whether small companies' filed accounts include turnover.
  - New `filings_xbrl` connector for EU and UK listed companies (filings.xbrl.org).
  - New `wikidata` connector (revenue P2139, employees P1128) as a tier C fallback.
- Formula: sum of company revenue × product share × share in the target geography, divided by the coverage share of the companies found. Anchor the coverage share with concentration ratios from the Economic Census if the API provides them (check).
- Wiring, which also covers workstream E:
  - Add the method name to `core.models.Method` (`backend/core/models.py:68`).
  - Add a migration, because the database check `methodrun_method_valid` lists allowed names. `MethodRun.method` is `max_length=20`, so names must be 20 characters or fewer.
  - Add it to `MethodName` in `agent/llm/schemas.py:22`; `calc/pipeline.py:324` rejects names not in `Method.values`.
  - Add `_Builder.company_buildup` in `agent/nodes/binding.py`, and update the `plan_methods` prompt and `DEFAULT_PLAN`.
  - Fold in the unreachable EDGAR fallback at `binding.py:668-672`.
- UI: list the companies and their revenue on the Calculation tab (`MethodTree`).
- Tests: cassettes for each new connector, a binding test, and a graph test with a fake LLM. `calc/tests/test_pipeline.py` runs property tests over every registered formula, so the new formula is covered automatically.
- Risk: most companies report revenue for the whole firm, so the product share stays an assumption. The method helps most where one product is most of a company's revenue.

### D. Measured shares instead of guessed ones (L)

Each new connector follows `BaseConnector` (`sources/connectors/base.py`): a class, an entry in `sources/registry.py`, an entry in `data/sources/data_sources.json`, a vcrpy cassette, and a variable in `backend/.env.example`.

| Source | What it anchors | Notes |
| --- | --- | --- |
| Census Economic Census product lines | Niche share and seller-product share | Today only `ecnbasic` 2022 is used; find the product-line dataset id (check) |
| BLS Consumer Expenditure Survey | Annual household spend for B2C bottom-up | Today only QCEW is used |
| BEA input-output (Use table) | B2B spend share: how much the buyer industry buys from the seller industry | Today only GDP by Industry table 1 is used |
| BEA NIPA personal consumption by function | Parent market for B2C top-down | |
| Census AIES | Industry revenue newer than `ecnbasic` 2022 | Replaced the retail and services annual surveys; time series released 10 Sep 2026 |
| Census SUSB | Size-class shares for SAM segments | Mostly bulk files, so it needs a loader rather than a live API |
| Eurostat structural business statistics and PRODCOM | EU product-level data | Existing SDMX base class |
| FRED | Deflators and exchange rates | One key |

Later, only if benchmark gaps point there: CMS national health expenditure, EIA, openFDA, USDA NASS.

- Binding: when an anchoring fact exists, the assumption slot gets an `implied_value` from it. The existing anchoring path (`supporting_fact_ids` in `propose_assumptions.py`) then treats the slot as anchored, so it avoids the 3× widening and the tier C cap.
- Add the new sources to the country dispatch in `agent/nodes/fetch_official.py:32-60`.
- Tests: one cassette per connector, binding tests that show a slot becoming anchored.

### E. Cross-country analog method `cross_country_analog` (M)

The name is exactly 20 characters, which fits `max_length=20`.

- Formula: reference-country spend per person (or per unit of GDP) × target population × income adjustment. Per-person household consumption at purchasing-power parity comes from World Bank data already fetched.
- `fetch_official` also fetches the US figures for the same codes through the taxonomy concordances.
- Binding: `_Pool.items` (`binding.py:250`) filters by the target geography, so it needs a reference-geography argument. `MONEY_EXCLUDED` (`binding.py:78-96`) drops "per capita" and "gdp" facts, so relax it for this builder only.
- Always capped at tier C. Most useful for India and the UK, where official data is thin.
- Uses the same wiring as workstream C (method name, migration, schema, prompt).

### F. Scope of published figures (M)

Report mills disagree mainly because they define the market differently, so figures need comparing on the same basis.

- New prompt `extract_figures.v4`: `ExtractedFigure` (`agent/llm/schemas.py`) gains `value_basis` (vendor revenue, end-user spend or unknown), `includes_services` and `includes_hardware`. Store them in the `FigureMeta` JSON in `evidence/geography.py:118`, so no migration is needed.
- When a figure's basis differs from `MarketSpec.value_basis`, drop its tier one step, tell the `scope_adjustment` slot so the proposer can adjust, and flag it in `PublishedComparison`.
- Count copies of one press release as one source: the same value within 1% from the same original publisher.
- Tests: extraction fixtures with and without scope wording, and a validator test for the tier drop.

### G. Model ensemble for assumptions (M)

- Add `gateway.structured_ensemble()` in `agent/llm/gateway.py`. It calls two or three different provider routes in parallel and is controlled by a new setting, `LLM_ENSEMBLE_ROUTES`, which is off when empty.
- Confidential estimates use only the routes already allowed for confidential prompts (OpenAI and Ollama). Public estimates may use other providers.
- In `propose_assumptions`, take the median of each slot's low, base and high across models, and widen the range to cover the spread between models. Keep the rationale of the model closest to the median. Run the existing independence and circularity checks after combining.
- Total and log the cost of each estimate; cost is only logged per call today and there is no budget.
- Check first: Celery has no `time_limit`, and a local Ollama call can take several minutes, so ensembles should run only on hosted routes.
- Keep it only if the benchmark improves (Stage 4 rule).

### H. Sensitivity view (M)

- New `calc/sensitivity.py`: for each leaf input, set it to its low and then its high with the others at base, recompute the central value through `engine.run_formula`, and rank inputs by the swing. `formula.fn` is pure, so this is feasible.
- New endpoint `GET /estimates/{id}/sensitivity`, computed on request and cached. Update `api_contracts.md` and the generated TypeScript types.
- Frontend: a `SensitivityChart` in `frontend/src/components/data/charts/` on the Overview tab, and a "review these first" mark on the top three inputs in `AssumptionEditor`. Follow `frontend/uiux_reform.md`.
- Tests: ranking on a known formula, endpoint permissions (add to `backend/tests/test_permissions_matrix.py`), component test.

### I. Caching (S)

- Cache search results by query for 30 days in Redis, next to the Tavily credit counter in `evidence/search.py`. Tavily is capped at 900 credits a month.
- Reuse official-API responses within a time-to-live, so repeat runs give the same answer and use fewer rate-limited calls (OECD allows about 60 downloads an hour).

## 5. Free data sources

Findings from 11 Dec 2026. Some limits come from secondary sources and must be confirmed against official documentation before building.

### Already connected

Census CBP, Economic Census (`ecnbasic`) and Nonemployer; BEA GDP by Industry; BLS QCEW; Eurostat, OECD, ILOSTAT and UNdata (SDMX); World Bank; Data Commons; UN Comtrade; MoSPI; data.gov.in; Companies House (company counts only). Registered but never queried: SEC EDGAR, GLEIF, OpenAlex, Adzuna.

### To add

| Priority | Source | Gives | Access |
| --- | --- | --- | --- |
| 1 | SEC EDGAR `companyfacts` and `frames` | Competitor revenue; `frames` returns one figure for every filer | No key; 10 requests a second; declared User-Agent |
| 2 | Census AIES | Revenue and e-commerce by industry from 2023 | Key |
| 3 | Census Economic Census product lines | Revenue by product line | Key |
| 4 | BLS Consumer Expenditure Survey | Household spend per category | Key; 500 queries a day |
| 5 | BEA input-output and PCE tables | Industry purchasing; consumer spend by function | Key |
| 6 | Wikidata SPARQL | Revenue and employees for private and non-US companies | No key; 60-second timeout |
| 7 | filings.xbrl.org | EU and UK annual reports as data | No key |
| 8 | FRED | Deflators, exchange rates, mirrored US series | Key |
| 9 | Sector sources: CMS, openFDA, EIA, USDA NASS, Our World in Data, IEA (CC BY-NC-SA; fine for non-commercial use) | Sector spend and volumes | Mostly free keys |
| 10 | Demand signals: npm, PyPI, GitHub, Stack Overflow survey, GDELT | Adoption proxies for software | Mostly no key |

### Changes to plan around

- Census now requires a key for every query.
- The free Crunchbase API has been discontinued.
- OpenAlex has required a key since Feb 2026.
- Brave Search's no-card free tier has ended; Tavily gives 1,000 credits a month and SerpApi 250 searches.
- The IMF's legacy data portal was retired on 5 Nov 2025 and dataset codes changed.
- pytrends was archived in Apr 2025, and the official Google Trends API is open only to approved testers.
- US federal statistical agencies have lost staff and some series have been discontinued or delayed, so keep fallbacks and cache results.
- Statista is paywalled: do not scrape it.

## 6. Stages and gate

| Stage | Workstreams | Exit check |
| --- | --- | --- |
| 1. Measure | A, 0, I | Baseline recorded on at least 30 reviewed cases, with the results written into this document |
| 2. Honest ranges | B, H | P10–P90 coverage between 70% and 90% by leave-one-out |
| 3. Better inputs | D, C | Median absolute log10 error lower than the Stage 1 baseline |
| 4. More methods | E, F, G | Each change kept only if the benchmark improves; otherwise switched off or removed |

After every stage, run `run_accuracy` and record the result in a table at the end of this document.

### Provisional Phase 2b gate

Set after the baseline run, starting from these targets on reviewed cases:

- at least 60% within a factor of two;
- median absolute log10 error of 0.3 or less (about a factor of two);
- P10–P90 coverage between 70% and 90%.

If the baseline shows these targets are unreachable with free data, lower them and record why. Do not tune the model or prompts against the same cases used to score it: keep about a fifth of the cases as a held-out set that is scored but never used for tuning or calibration.

## 7. Risks and open questions

- **Circular references.** If a benchmark figure also comes from Census, Eurostat or ONS, the tool is partly graded against its own input. The `circular_with` column marks these cases for separate scoring.
- **Small calibration sample.** With 30 to 50 cases, use one global factor and report its uncertainty.
- **Reference quality.** Three of the 13 existing cases rest on a press report of the source, and every case needs human review before it counts.
- **Unreliable US data.** Federal series may be late or withdrawn. Cache and keep fallbacks.
- **Cost and speed.** Ensembles, company look-ups and Monte Carlo add time and calls. Local Ollama is slow and Celery has no time limit.
- **Company build-up scope.** Company revenue covers the whole firm, so product share is still an estimate.
- **Meaning of `range` changes.** Workstream B changes what the displayed range means for API clients and Excel formulas. Clients must ignore unknown fields (`api_contracts.md` §13), but the meaning change needs an announcement in the Excel add-in notes.
- **Open question for the team.** Who reviews benchmark rows? The set cannot grow past 13 cases without a named reviewer.

## 8. Benchmark results log

Filled in after each stage.

| Date | Stage | Cases | Within ×2 | Median \|log10 error\| | P10–P90 coverage | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| | Baseline | | | | | |

## 9. Stage 1 status (11 Dec 2026)

Stage 1 code is written and its tests pass. The exit check is **not met**: no baseline has been run, and fewer than 30 cases are reviewed (none are, as of today). Tests: 717 passed across `apps/calc`, `apps/agent`, `apps/evidence`, `apps/sources`, `apps/estimates` and `core`.

| Item | State | Where |
| --- | --- | --- |
| A. Benchmark | Built. `python manage.py run_accuracy --label baseline --include-unreviewed` runs `cases.csv` and writes JSON and markdown to `backend/data/benchmarks/results/`. Scores log10 error, within ×2, and whether the range contains the published value. Reports separately for independent, circular, tuning and held-out cases (one in five, chosen by a hash of the case name). Unreviewed rows are skipped unless `--include-unreviewed` is given, and such runs are marked provisional | `apps/agent/benchmark.py` (pure scoring), `apps/agent/evaluation.py` (shared helpers), `apps/agent/management/commands/run_accuracy.py`; `run_evaluation` now uses the shared helpers |
| `cases.csv` columns | Added `target_year`, `geography`, `buyer_type`, `circular_with`, `reviewed_by`, `reviewed_on`. The first three are filled for the 13 rows (buyer type from `docs/evaluation_set_notes.md`, financial years by the year they end). `circular_with`, `reviewed_by` and `reviewed_on` are empty: a person must fill them | `backend/data/benchmarks/cases.csv` |
| Candidate cases | 27 drafted rows (US 7, GB 5, DE 6, FR 1, EU 2, IN 6; 18 B2B, 9 B2C), each read from an opened page. They are in a separate file and do not count until a person reviews them and moves them into `cases.csv`. Nine rest on a press report; eight are Mordor Intelligence niche figures. Review first: `us_internet_advertising_revenue_2024` (the pages never label the figure as US-only), `de_software_market_revenue_2024` (a June 2024 forecast, not an actual), `eu_cosmetics_personal_care_retail_sales_2025` (country list not stated), `in_pharma_market_mat_dec2024` (B2B label assumed), `in_media_entertainment_sector_2024` (rounded, mixed B2B and B2C), `in_gcc_revenue_fy24` (captive centres, not an open market), `gb_space_industry_income_fy2022_23` (real terms, includes broadcasting) | `backend/data/benchmarks/cases_candidates.csv` |
| 0. Unit-scale check | Built. Reads German, French, Spanish, Dutch and Italian scale words and decimal commas ("5,16 Mrd. €" is 5.16 billion). Rejects ambiguous scales ("Billion", "bln", "mil"), ambiguous number formats, and a money market size below 100,000 currency units. The EUR 5.16K case is covered by a test | `apps/evidence/validate.py` |
| 0. Per-household × head count | Built. The bottom-up spend slot now records its buyer basis (persons, households or businesses). A spend described as "per household" against a persons count is rejected and re-asked once; a rationale that shows the conversion is accepted. Only explicit wording is judged | `apps/agent/nodes/binding.py` (`buyer_basis`), `apps/agent/nodes/propose_assumptions.py` (`_basis_conflict`) |
| 0. Down-weight unanchored priors | Built. A method that rests on an unanchored prior has its raw weight multiplied by `CALC_TRIANGULATION["unanchored_prior_weight"]` (default 0.5). Tier D stays 0. The blend node records the same weights, so lineage still recomputes the range | `apps/calc/triangulate.py`, `apps/calc/pipeline.py` |
| 0. Worldwide figure scaling | **Not built; design only** (below) | |
| 0. UK accounting codes | **Skipped.** Earlier logs (`backend/var/eval/gate_run2`, `codes_fix2`) show the software-publishing code 58290 was retrievable and was sometimes chosen, so retrieval is not the fault: the bad choice (62020, 63110, 69201) is model variance (build plan follow-up 4). A hard-coded boost could not be checked against real candidate lists offline and would fit the benchmark. Revisit with the benchmark's repeat runs, or a stronger model for code mapping only | |
| I. Caching | Built. Search results are cached per provider, normalised query and parameters (default 30 days, `SEARCH_CACHE_TTL_SECONDS`); a Tavily cache hit costs no credit. Official API responses are cached by redacted request (default 7 days, `SOURCE_RESPONSE_CACHE_TTL_SECONDS`; only 2xx, capped at 20 MB; the host allow-list runs before the lookup and the rate limiter is not charged on a hit). Secrets are kept out of keys, cached values and logs. Both TTLs are 0 in tests; `SEARCH_CACHE_BYPASS` and `SOURCE_RESPONSE_CACHE_BYPASS` force fresh data | `apps/evidence/search.py`, `core/http.py`, `apps/sources/connectors/base.py`, `config/settings/` |

### Design for worldwide figure scaling (not built)

Stopped because a clean version touches about nine files. No migration is needed.

- **Formula:** `geo_scale.v1` in a new `calc/formulas/geoscale.py`, registered with the other formulas: `value × country_stat / world_stat`.
- **Engine:** a `geo_scale_node` in `calc/engine.py`, like `convert_node`. It must check that the two statistics share a currency and set the node's worst tier to C.
- **Plan:** a `"scale"` plan section whose references are resolved in `_Context.resolve` before the currency conversion and growth adjustment (`calc/pipeline.py`, `agent/nodes/calculate.py`).
- **Binding:** `published()` in `agent/nodes/binding.py` accepts a worldwide (`WLD`) market-size figure plus the country's and the world's GDP (household consumption for B2C).
- **Evidence:** `gather_evidence.py` stops excluding `WLD` figures and keeps their geography code. Unknown geography stays excluded.
- **Data:** `fetch_official.py` fetches only population and household consumption, and only for B2C. GDP is not fetched and the world aggregate is never queried. The World Bank connector already accepts `WLD`, so one extra call per run is needed.
- **Tests:** `test_geoscale.py`, plus binding and pipeline tests.
- **Risks:** a country's share of world GDP is a crude proxy for its share of a market; the figure's year and the statistics' year must be aligned; slots and grading must not treat the result as an exact-scope figure.

### Known issues from the Stage 1 work

- **Grading rule changed by someone else.** The working tree contains an edit to `_priors` in `apps/calc/pipeline.py` that is not part of this plan: every assumption without a supporting fact now counts as an unanchored prior, including ones a user has edited. The new down-weighting therefore applies to user-edited assumptions too. Confirm this is intended.
- **Cache staleness.** Cached official responses and search results can be up to 7 and 30 days old, and a rotated API key keeps hitting old entries until the TTL expires. Use the bypass settings for a fresh run. Cached bodies are held in Redis, so memory use grows and production eviction settings decide how long entries last.
- **Shared test database.** Parallel test runs against the same `test_tamsquare` database collide (one run saw hundreds of "database does not exist" errors). Run suites one at a time, or set `TEST_DB_NAME` per run.

### What is needed to meet the Stage 1 exit check

1. A named person reviews `cases.csv` and the candidate rows, filling `reviewed_by`, `reviewed_on` and, where an official source is also an input, `circular_with`. The candidates move into `cases.csv` only after review.
2. Run `python manage.py run_accuracy --label baseline` on at least 30 reviewed cases, ideally on a clean commit so the baseline matches known code. A provisional run on the 13 unreviewed rows is possible first (`--include-unreviewed`), but must not be quoted as accuracy.
3. Record the result in §8.
