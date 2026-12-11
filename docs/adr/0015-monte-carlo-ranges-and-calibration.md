# AD-15: Show calibrated Monte Carlo ranges, and keep interval bounds alongside

Status: Proposed · 11 Dec 2026

## Context

Every method range is computed by interval arithmetic (`calc/ranges.py`): products take the lowest and
highest corner of the inputs' low and high values. With several multiplied assumptions this inflates
the range. Four assumptions each 3× wide give an 81× range, which is a main reason most estimates are
graded D. The interval is a worst case, not a likely range.

Language-model ranges are also too narrow when stated directly: in published work, nominal 99%
intervals contained the true value about 65% of the time, and calibrating them against known answers
restored coverage (arXiv 2510.26995). We have 13 reference figures (`backend/data/benchmarks/cases.csv`)
and nothing that scores them.

A seeded Monte Carlo function already exists (`calc/ranges.py:142`, triangular draws, P10/P50/P90) but is
used only in tests. `calc/lineage.py` recomputes every stored node with `formula.fn` and flags any
mismatch, and `pipeline._central_node` requires the blend node to equal the triangulated range, so the
stored interval range cannot simply be replaced.

## Decision

1. Run one seeded Monte Carlo pass per method over its leaf inputs, and blend methods as a mixture of
   their samples weighted by the existing triangulation weights.
2. Keep the interval range as `bounds` and store Monte Carlo as a separate result (`p10`, `p50`, `p90`,
   `mc_seed`, `mc_samples`). Lineage re-runs the Monte Carlo from the stored seed.
3. Apply a calibration factor, learned on the log scale from the accuracy benchmark with split-conformal
   prediction, as a new `blend.v3` formula. The factor is stored in
   `backend/data/benchmarks/calibration.json` with a version and the benchmark run it came from.
4. The displayed `range` becomes the calibrated P10–P90. `bounds` carries the interval range.
   Both are additive in the API (`api_contracts.md` §13), but the meaning of `range` changes, and the
   Excel `TAM.RANGE` function follows it.
5. This is accepted only after the accuracy benchmark (`docs/accuracy_plan.md`, workstream A) exists and
   shows P10–P90 coverage between 70% and 90% by leave-one-out. Until then the status stays Proposed.

## Alternatives

| Option | Why not |
| --- | --- |
| Keep interval arithmetic | Ranges stay inflated; the grade says little about real uncertainty |
| Replace the interval range with Monte Carlo output | Breaks lineage recomputation and the blend equality check |
| Monte Carlo without calibration | Triangular draws over language-model ranges inherit their overconfidence |
| Calibrate by hand-picked factors | Not repeatable, and no way to show coverage |
| Bootstrap model ensembles to estimate spread | Repeated sampling of one model shares its bias (arXiv 2611.16315) |

## Consequences

- Ranges become narrower and, once calibrated, honest about coverage. The grade thresholds in
  `calc/grading.py` (spread above 10× and 100×) were tuned on interval ranges and need retuning on the
  calibrated ones.
- Every formula needs an array version (`array_fn`) that a property test checks against `fn`.
- A migration adds the Monte Carlo columns to `MethodRun` and `EstimateResult`.
- Calibration depends on the benchmark. With fewer than about 50 cases it is one global factor with a
  wide uncertainty, and it must be re-learned after any change to methods or prompts.
- Clients that read `range` see the calibrated value. The Excel add-in notes must say so.
