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

Status (11 Dec 2026): `cases.csv` holds 13 cases, each with a figure read from a page that was
opened on that date. Six extra columns follow the seven above (`reference_publisher`,
`reference_year`, `units_as_published`, `range_basis`, `source_type`, `period_note`); the loader,
when it is written, must ignore or map them. Every published figure here is a single value, so
`expected_low` equals `expected_high` and `range_basis` says `point`. Tolerance (decided 11 Dec 2026): a
case is **within range** when the tool's base value lies in `[value / 2, value x 2]` around the
published value (a factor band of two). Also report `log10(tool base / published)` for every case,
and whether the tool's own low-to-high range overlaps the published value as a secondary check, so
that a very wide range cannot pass on its own. The band is the same for every case, including the
three rows that rest on a press report of the source; those are flagged in the notes. Sources, caveats and the cases that could not
be verified are in `docs/evaluation_set_notes.md`. A person still needs to review each row before
it is used to judge accuracy. Rows are only added when the figure is verified, so the target of
30 to 50 cases is not met.

## Running the benchmark

`python manage.py run_accuracy --label baseline` runs every reviewed case end to end and writes
JSON and markdown to `results/` (`apps/agent/benchmark.py` has the scoring rules above).
Rows without `reviewed_by` and `reviewed_on` are skipped; `--include-unreviewed` runs them and marks
the run provisional. Six columns follow the template's: `target_year`, `geography`, `buyer_type`
(B2B or B2C), `circular_with` (an official source the tool also ingests, so the case tests
grounding rather than accuracy), `reviewed_by` and `reviewed_on`. One case in five (chosen by a
hash of its name) is held out: report it, but never tune prompts, weights or calibration on it.
`cases_candidates.csv` holds drafted rows that no person has reviewed yet; they do not count until
moved into `cases.csv`. Plan: `docs/accuracy_plan.md`.
