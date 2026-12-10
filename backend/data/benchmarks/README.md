# Evaluation set

`cases.csv` feeds `evaluation_benchmarkcase` (`database_schema.md` §3.9). Target: 30–50 industries
across the US, EU, UK and India (`build_plan.md` Phase 0 task 6).

Rules for each row:

- `expected_low` / `expected_high`: the published reference range, in `currency`, for the exact
  scope and year in `question`. Rescale nothing by hand; if the reference covers a different
  scope or year, pick another reference.
- `reference_title` and `reference_url`: the public page the range comes from. Prefer official
  statistics, then filings, then large-firm reports that state their method.
- Mix B2B and B2C, niche and broad markets, and all four regions.

The file currently has only its header: the reference ranges still need to be researched and
checked by a person before they are used to judge accuracy.
