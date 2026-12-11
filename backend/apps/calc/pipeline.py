"""Calculation pipeline: method plan → traced nodes → triangulation → grade → new revision.

Contract 4 (Phase 2). The agent stores the plan on ``Estimate.spec["method_plan"]``::

    {"methods": [{"method": "bottom_up", "formula_id": "bottom_up.v1", "geography": "US",
                  "inputs": {"buyers": [{"fact": "<uuid>"}],
                             "annual_spend": [{"assumption": "annual_spend_us"}]}}],
     "fx": [{"from": "INR", "to": "USD", "rate": {"fact": "<uuid>"}, "invert": true}],
     "adjust": [{"fact": "<uuid>", "growth": {"fact": "<uuid>"},
                 "years": {"assumption": "year_offset_us"}}],
     "sam": [ ...entries like "methods", formula sam.bottom_up.v1 (optional) ],
     "som": [ ...entries like "methods", formula som.bottom_up.v1 (optional) ]}

Rules:
- Facts must be active; assumptions are referenced by key, must belong to the estimate, and the
  current version is used. Money in another currency is converted with the plan's fx entries
  as traced ``fx.convert.v1`` nodes. An fx rate means TO per 1 FROM; with ``"invert": true``
  the referenced rate is FROM per TO (e.g. World Bank INR per USD) and a traced
  ``fx.invert.v1`` node (1 / rate) comes first. Without a direct entry, FROM→USD→TO is used
  when both legs are in the plan.
- Each method is computed per geography and the geographies are added with ``sum.v1``; one
  MethodRun per (measure, method, route). A method that cannot be computed for every
  geography is recorded as ``insufficient_data`` with the reason, and listed in ``problems``.
- A published figure for another year than the target is brought to the target year with a
  traced ``growth_adjust.v1`` node (figure × (1 + growth)^years): the plan's "adjust" entry names
  the figure, the report's stated growth rate (a fact) and the years (an assumption). It is
  applied after any currency conversion, wherever that fact is used.
- TAM methods are triangulated (tier D never sets the central value; InsufficientEvidence
  propagates when no method can). The triangulated value is a ``blend.v1`` node (blend.v2 when
  the methods that carry weight are more than 2× apart and the range is widened to span them),
  so SAM top-down (TAM × Π segment shares, from SamSegment rows) and SOM top-down (SAM × achievable
  share, from SomSetting) stay fully traceable.
- SAM bottom-up (plan "sam") and SOM bottom-up (plan "som", or reachable customers taken from
  the SAM bottom-up buyers) are triangulated with the top-down route; > 2× apart sets the
  divergence flag. A measure derived only from its parent inherits the parent's grade; with
  both routes it gets the worse of the two.
- Everything is written in one transaction on a new revision; the lineage is then verified
  and any problem is returned in ``CalculationOutcome.problems``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.calc.engine import TIER_ORDER, CalcError, NodeResult, convert_node, run_formula
from apps.calc.formulas.aggregate import blend_role
from apps.calc.formulas.registry import Formula, get_formula
from apps.calc.grading import GradeResult, grade
from apps.calc.lineage import LineageReport, verify_lineage
from apps.calc.persist import LineageWriter, assumption_value, fact_value, new_revision
from apps.calc.triangulate import InsufficientEvidence, MethodOutcome, Triangulation, triangulate
from apps.calc.values import CalcValue
from apps.estimates.models import CodeMapping, Estimate, EstimateResult, SamSegment, SomSetting
from apps.ledger.models import Assumption, Fact, FactStatus
from core.models import Method

DEFAULT_SOM_HORIZON = 3
GROWTH_ADJUST = "growth_adjust.v1"


class PlanError(CalcError):
    """The method plan is missing or malformed."""


class _Unresolved(CalcError):
    """One input reference cannot be used (missing, inactive, foreign, no fx rate)."""


@dataclass
class CalculationOutcome:
    revision: int
    results: dict[str, EstimateResult]  # measure → result
    problems: list[str] = field(default_factory=list)
    lineage: LineageReport | None = None


@dataclass
class _Entry:
    method: str
    formula: Formula
    geography: str
    inputs: dict[str, list[Any]]  # role → references


@dataclass
class _MethodRun:
    measure: str
    method: str
    route: str | None
    formula_id: str
    node: NodeResult | None = None
    note: str = ""


@dataclass
class _Measure:
    measure: str
    runs: list[_MethodRun]
    triangulation: Triangulation | None = None
    grade: GradeResult | None = None
    horizon_years: int | None = None
    node: NodeResult | None = None  # traced central value (input to the next measure)


def _method_word(method: str) -> str:
    return method.replace("_", "-")


# --- input resolution --------------------------------------------------------------------------


class _Context:
    """Prefetched facts and assumptions, fx rates, and every node computed so far."""

    def __init__(self, estimate: Estimate, plan: Mapping[str, Any]) -> None:
        self.estimate = estimate
        self.currency: str = estimate.currency
        self.nodes: dict[str, NodeResult] = {}
        fact_ids = {ref["fact"] for ref in _all_refs(plan) if _is_uuid(ref.get("fact"))}
        self.facts = {str(f.pk): f for f in Fact.objects.filter(pk__in=fact_ids)}
        assumptions = list(Assumption.objects.filter(estimate=estimate))
        self.by_key = {a.key: a for a in assumptions}
        self.by_id = {str(a.pk): a for a in assumptions}
        # (FROM, TO) → (rate reference, invert): invert means the referenced rate is FROM per
        # TO (e.g. an official INR-per-USD rate used for INR → USD), so 1 / rate is used.
        self.fx: dict[tuple[str, str], tuple[Any, bool]] = {}
        for entry in plan.get("fx") or []:
            if isinstance(entry, Mapping) and entry.get("from") and entry.get("to"):
                pair = (str(entry["from"]).upper(), str(entry["to"]).upper())
                self.fx[pair] = (entry.get("rate"), entry.get("invert") is True)
        self._converted: dict[tuple[str, str], CalcValue] = {}
        self._rates: dict[tuple[str, str], CalcValue] = {}
        # fact id → (growth rate reference, years reference) for year-adjusted figures
        self.adjust: dict[str, tuple[Any, Any]] = {}
        for entry in plan.get("adjust") or []:
            if isinstance(entry, Mapping) and entry.get("fact"):
                self.adjust[str(entry["fact"])] = (entry.get("growth"), entry.get("years"))
        self._adjusted: dict[str, CalcValue] = {}

    # References -------------------------------------------------------------------------
    def value(self, ref: Any) -> CalcValue:
        if not isinstance(ref, Mapping) or len(ref) != 1:
            raise _Unresolved(
                f"input reference {ref!r} must be {{'fact': id}} or {{'assumption': key}}"
            )
        if "fact" in ref:
            fact = self.facts.get(str(ref["fact"]))
            if fact is None:
                raise _Unresolved(f"fact {ref['fact']} does not exist")
            return fact_value(fact)  # CalcError if superseded or rejected
        if "assumption" in ref:
            assumption = self.by_key.get(str(ref["assumption"]))
            if assumption is None:
                raise _Unresolved(
                    f"assumption {ref['assumption']!r} is not defined for this estimate"
                )
            return assumption_value(assumption)
        raise _Unresolved(f"input reference {ref!r} must name a fact or an assumption")

    def assumption(self, assumption_id: Any, what: str) -> CalcValue:
        assumption = self.by_id.get(str(assumption_id))
        if assumption is None:
            raise _Unresolved(f"{what} assumption does not belong to this estimate")
        return assumption_value(assumption)

    def rate(self, pair: tuple[str, str]) -> CalcValue:
        """TO per 1 FROM for a plan fx entry; an inverted entry is a traced fx.invert.v1 node."""
        if pair in self._rates:
            return self._rates[pair]
        ref, invert = self.fx[pair]
        rate = self.value(ref)
        if invert:
            node = run_formula(
                "fx.invert.v1",
                {"rate": [rate]},
                key=f"fx.rate.{pair[0]}.{pair[1]}",
                label=f"{pair[1]} per {pair[0]} (1 / {rate.label})"[:300],
                currency=self.currency,
            )
            rate = self.add(node).as_value()
        self._rates[pair] = rate
        return rate

    def in_currency(self, value: CalcValue) -> CalcValue:
        """Money in another currency → traced fx.convert.v1 node(s) in the estimate currency.

        A direct FROM→TO entry is used when the plan has one; otherwise FROM→USD→TO when the
        plan has both legs (two traced conversions)."""
        if value.unit != "money" or value.currency == self.currency:
            return value
        cache_key = (value.kind, value.ref)
        if cache_key in self._converted:
            return self._converted[cache_key]
        source = str(value.currency)
        if (source, self.currency) in self.fx:
            steps = [(source, self.currency)]
        elif (source, "USD") in self.fx and ("USD", self.currency) in self.fx:
            steps = [(source, "USD"), ("USD", self.currency)]
        else:
            raise _Unresolved(
                f"{value.label} is in {value.currency}; the plan has no fx rate "
                f"{value.currency}→{self.currency} (nor both legs via USD)"
            )
        converted = value
        for pair in steps:
            step = "" if pair[1] == self.currency else f"{pair[1]}."  # intermediate leg
            key = f"fx.{step}{value.kind}.{value.ref}"
            node = convert_node(
                converted,
                self.rate(pair),
                to_currency=pair[1],
                key=key[:100],
                label=f"{value.label} in {pair[1]}"[:300],
            )
            converted = self.add(node).as_value()
        self._converted[cache_key] = converted
        return converted

    def adjusted(self, value: CalcValue, original: CalcValue) -> CalcValue:
        """A year-adjusted fact → traced growth_adjust.v1 node in the target year. `value` is
        the fact after any currency conversion, `original` the fact itself; any other value is
        returned as is."""
        key = original.ref
        if original.kind != "fact" or key not in self.adjust:
            return value
        if key in self._adjusted:
            return self._adjusted[key]
        growth_ref, years_ref = self.adjust[key]
        growth = self.value(growth_ref)
        years = self.value(years_ref)
        node = run_formula(
            GROWTH_ADJUST,
            {"value": [value], "growth_rate": [growth], "years": [years]},
            key=f"growth.fact.{key}"[:100],
            label=f"{value.label} brought to the target year"[:300],
            currency=self.currency,
        )
        adjusted = self.add(node).as_value()
        self._adjusted[key] = adjusted
        return adjusted

    def resolve(self, refs: Sequence[Any]) -> list[CalcValue]:
        values = [self.value(ref) for ref in refs]
        return [self.adjusted(self.in_currency(v), v) for v in values]

    def add(self, node: NodeResult) -> NodeResult:
        if node.key in self.nodes and self.nodes[node.key] != node:
            raise CalcError(f"node key {node.key!r} computed twice")
        self.nodes[node.key] = node
        return node


def _is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError):
        return False
    return True


def _all_refs(plan: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    refs: list[Mapping[str, Any]] = []
    for section in ("methods", "sam", "som"):
        for entry in plan.get(section) or []:
            inputs = entry.get("inputs") if isinstance(entry, Mapping) else None
            for values in (inputs or {}).values() if isinstance(inputs, Mapping) else []:
                for ref in values if isinstance(values, list) else [values]:
                    if isinstance(ref, Mapping):
                        refs.append(ref)
    for entry in plan.get("fx") or []:
        if isinstance(entry, Mapping) and isinstance(entry.get("rate"), Mapping):
            refs.append(entry["rate"])
    for entry in plan.get("adjust") or []:
        if isinstance(entry, Mapping):
            refs.extend(
                r for r in (entry.get("growth"), entry.get("years")) if isinstance(r, Mapping)
            )
    return refs


# --- plan parsing ------------------------------------------------------------------------------


def _load_plan(estimate: Estimate) -> dict[str, Any]:
    spec = estimate.spec if isinstance(estimate.spec, dict) else {}
    plan = spec.get("method_plan")
    if not isinstance(plan, dict):
        raise PlanError("the estimate has no method plan (spec['method_plan'])")
    for section in ("methods", "fx", "sam", "som"):
        if plan.get(section) is not None and not isinstance(plan[section], list):
            raise PlanError(f"method_plan[{section!r}] must be a list")
    return plan


def _parse_entries(
    raw: list[Any], *, measure: str, route: str | None, problems: list[str]
) -> dict[str, list[_Entry]]:
    """Group plan entries by method; drop (with a problem) entries that cannot be used."""
    groups: dict[str, list[_Entry]] = {}
    for i, item in enumerate(raw):
        where = f"{measure} plan entry {i + 1}"
        if not isinstance(item, Mapping):
            problems.append(f"{where} is not an object")
            continue
        try:
            formula = get_formula(str(item.get("formula_id")))
        except KeyError:
            problems.append(f"{where}: unknown formula {item.get('formula_id')!r}")
            continue
        method = str(item.get("method") or formula.method)
        if formula.measure != measure or formula.method != method or formula.route != route:
            problems.append(
                f"{where}: formula {formula.id} does not compute {measure} by {method}"
                + (f" ({route} route)" if route else "")
            )
            continue
        if method not in Method.values:
            problems.append(f"{where}: unknown method {method!r}")
            continue
        inputs = item.get("inputs") or {}
        if not isinstance(inputs, Mapping):
            problems.append(f"{where}: inputs must be an object")
            continue
        groups.setdefault(method, []).append(
            _Entry(
                method=method,
                formula=formula,
                geography=str(item.get("geography") or "").strip().upper(),
                inputs={
                    str(role): (list(refs) if isinstance(refs, list) else [refs])
                    for role, refs in inputs.items()
                },
            )
        )
    return groups


# --- computation -------------------------------------------------------------------------------


def _compute_method(
    ctx: _Context,
    measure: str,
    method: str,
    entries: list[_Entry],
    *,
    route: str | None = None,
    defaults: Mapping[str, list[CalcValue]] | None = None,
) -> _MethodRun:
    """One method across its geographies; a failure for any geography fails the method."""
    prefix = measure.lower()
    formula_ids = {e.formula.id for e in entries}
    run = _MethodRun(measure, method, route, sorted(formula_ids)[0])
    word = _method_word(method)
    try:
        if len(formula_ids) > 1:
            raise CalcError(f"mixes formula versions {sorted(formula_ids)}")
        geos = [e.geography for e in entries]
        if len(set(geos)) != len(geos):
            raise CalcError(f"lists a geography twice ({', '.join(g or 'all' for g in geos)})")
        nodes: list[NodeResult] = []
        for e in entries:
            try:
                values = {role: ctx.resolve(refs) for role, refs in e.inputs.items()}
                for role, default in (defaults or {}).items():
                    values.setdefault(role, list(default))
                single = len(entries) == 1
                key = f"{prefix}.{method}" if single else f"{prefix}.{method}.{e.geography}"
                label = f"{measure}, {word}" + (f", {e.geography}" if e.geography else "")
                nodes.append(
                    run_formula(e.formula.id, values, key=key, label=label, currency=ctx.currency)
                )
            except (CalcError, ValueError) as exc:
                raise CalcError(f"{e.geography or 'all geographies'}: {exc}") from exc
        if len(nodes) == 1:
            run.node = ctx.add(nodes[0])
        else:
            for n in nodes:
                ctx.add(n)
            run.node = ctx.add(
                run_formula(
                    "sum.v1",
                    {"part": [n.as_value() for n in nodes]},
                    key=f"{prefix}.{method}",
                    label=f"{measure}, {word}, {len(nodes)} geographies",
                    currency=ctx.currency,
                )
            )
    except (CalcError, ValueError) as exc:
        run.node = None
        run.note = f"{measure} {word} method: {exc}"[:2000]
    return run


def _check_coverage(groups: dict[str, list[_Entry]], runs: list[_MethodRun]) -> None:
    """Methods must cover the same geographies, or they measure different markets."""
    geo_sets = {
        method: {e.geography for e in entries}
        for method, entries in groups.items()
        if all(e.geography for e in entries)
    }
    union = set().union(*geo_sets.values()) if geo_sets else set()
    for run in runs:
        covered = geo_sets.get(run.method)
        if run.node is not None and covered is not None and covered != union:
            run.node = None
            run.note = (
                f"{run.measure} {_method_word(run.method)} method covers "
                f"{', '.join(sorted(covered))} but the plan covers {', '.join(sorted(union))}"
            )


def _worst(tiers: list[str | None]) -> str | None:
    known = [t for t in tiers if t]
    return max(known, key=TIER_ORDER.__getitem__) if known else None


def _oldest(dates: list[date | None]) -> date | None:
    known = [d for d in dates if d]
    return min(known) if known else None


def _central_node(ctx: _Context, m: _Measure) -> NodeResult:
    """The triangulated range as a traced node (blend.v1), or the only contributing node."""
    tri = m.triangulation
    if tri is None:
        raise CalcError(f"{m.measure} has no triangulated value")
    by_method = {r.method: r.node for r in m.runs if r.node is not None}
    contributing = [
        (w.method, w.raw_weight, by_method[w.method]) for w in tri.methods if w.raw_weight > 0
    ]
    if len(contributing) == 1:
        return contributing[0][2]
    formula = get_formula("blend.v2" if tri.widened else "blend.v1")
    inputs = tuple((blend_role(method, weight), n.as_value()) for method, weight, n in contributing)
    by_role = {role: [v.range] for role, v in inputs}
    node = NodeResult(
        key=f"{m.measure.lower()}.triangulated",
        label=f"{m.measure}, triangulated",
        formula_id=formula.id,
        expression=formula.expression,
        unit="money",
        currency=ctx.currency,
        range=formula.fn(by_role).quantized(),
        inputs=inputs,
        worst_tier=_worst([n.worst_tier for _, _, n in contributing]),
        oldest_period_end=_oldest([n.oldest_period_end for _, _, n in contributing]),
    )
    if node.range != tri.range:
        raise CalcError(f"{m.measure} blend node does not match the triangulated range")
    return ctx.add(node)


def _triangulate(
    m: _Measure, target_year: int, priors: Mapping[str, Sequence[str]] | None = None
) -> Triangulation:
    """Methods that rest on an unanchored prior are down-weighted (triangulate.py); the weights
    are what _central_node records in the blend node, so lineage recomputes the same value."""
    outcomes = [MethodOutcome(r.method, r.node) for r in m.runs if r.node is not None]
    m.triangulation = triangulate(outcomes, target_year, unanchored=set(priors or {}))
    return m.triangulation


def _derived_grade(
    tri: Triangulation,
    parent_measure: str,
    parent: GradeResult,
    priors: Mapping[str, Sequence[str]] | None = None,
) -> GradeResult:
    """Grade of SAM/SOM: never better than the parent measure it was derived from."""
    contributing = {w.method for w in tri.methods if w.raw_weight > 0}
    inherited = GradeResult(
        parent.grade, parent.score, (f"inherits the {parent_measure} grade", *parent.reasons)
    )
    if contributing == {"top_down"}:
        return inherited
    own = grade(tri, priors)
    if "top_down" in contributing and inherited.grade > own.grade:  # "D" > "A": worse
        return inherited
    return own


# --- SAM and SOM ------------------------------------------------------------------------------


def _sam(
    ctx: _Context, plan: Mapping[str, Any], tam: _Measure, problems: list[str]
) -> _Measure | None:
    runs: list[_MethodRun] = []
    segments = list(SamSegment.objects.filter(estimate=ctx.estimate).order_by("id"))
    shares: list[CalcValue] = []
    for seg in segments:
        if seg.share_assumption_id is None:
            problems.append(f"SAM segment {seg.dimension} has no share assumption; not applied")
            continue
        try:
            shares.append(ctx.assumption(seg.share_assumption_id, f"SAM {seg.dimension} share"))
        except CalcError as exc:
            problems.append(str(exc))
    if shares:
        run = _MethodRun("SAM", "top_down", "top_down", "sam.top_down.v1")
        try:
            tam.node = tam.node or _central_node(ctx, tam)
            run.node = ctx.add(
                run_formula(
                    "sam.top_down.v1",
                    {"tam": [tam.node.as_value()], "segment_share": shares},
                    key="sam.top_down",
                    label="SAM, top-down (TAM × segment shares)",
                    currency=ctx.currency,
                )
            )
        except (CalcError, ValueError) as exc:
            run.note = f"SAM top-down route: {exc}"
        runs.append(run)
    groups = _parse_entries(
        plan.get("sam") or [], measure="SAM", route="bottom_up", problems=problems
    )
    for method, entries in groups.items():
        runs.append(_compute_method(ctx, "SAM", method, entries, route="bottom_up"))
    return _finish_derived(ctx, "SAM", runs, tam, problems)


def _som(
    ctx: _Context,
    plan: Mapping[str, Any],
    sam: _Measure | None,
    setting: SomSetting | None,
    problems: list[str],
) -> _Measure | None:
    runs: list[_MethodRun] = []
    if setting is not None and setting.share_assumption_id is not None:
        run = _MethodRun("SOM", "top_down", "top_down", "som.top_down.v1")
        try:
            if sam is None or sam.triangulation is None:
                raise CalcError("needs a SAM (set SAM segment shares or a bottom-up SAM)")
            sam.node = sam.node or _central_node(ctx, sam)
            share = ctx.assumption(setting.share_assumption_id, "SOM achievable share")
            run.node = ctx.add(
                run_formula(
                    "som.top_down.v1",
                    {"sam": [sam.node.as_value()], "achievable_share": [share]},
                    key="som.top_down",
                    label="SOM, top-down (SAM × achievable share)",
                    currency=ctx.currency,
                )
            )
        except (CalcError, ValueError) as exc:
            run.note = f"SOM top-down route: {exc}"
        runs.append(run)

    # Bottom-up: plan "som" entries; else reachable customers = SAM bottom-up segment buyers.
    defaults: dict[str, list[CalcValue]] = {}
    try:
        if setting is not None and setting.conversion_assumption_id is not None:
            defaults["conversion_rate"] = [
                ctx.assumption(setting.conversion_assumption_id, "SOM conversion rate")
            ]
        if setting is not None and setting.revenue_per_customer_assumption_id is not None:
            defaults["revenue_per_customer"] = [
                ctx.in_currency(
                    ctx.assumption(
                        setting.revenue_per_customer_assumption_id, "SOM revenue per customer"
                    )
                )
            ]
    except CalcError as exc:
        problems.append(f"SOM bottom-up route: {exc}")
        defaults = {}
    raw = list(plan.get("som") or [])
    if not raw and len(defaults) == 2:
        raw = _reachable_from_sam(plan)
        if not raw:
            problems.append(
                "SOM bottom-up route needs reachable customers: add 'som' entries or a "
                "bottom-up SAM ('sam' entries with segment_buyers) to the method plan"
            )
    groups = _parse_entries(raw, measure="SOM", route="bottom_up", problems=problems)
    for method, entries in groups.items():
        runs.append(
            _compute_method(ctx, "SOM", method, entries, route="bottom_up", defaults=defaults)
        )
    som = _finish_derived(ctx, "SOM", runs, sam, problems)
    if som is not None:
        som.horizon_years = setting.horizon_years if setting is not None else _default_horizon(ctx)
    return som


def _reachable_from_sam(plan: Mapping[str, Any]) -> list[dict[str, Any]]:
    """SOM bottom-up entries whose reachable customers are the SAM bottom-up segment buyers."""
    entries = []
    for e in plan.get("sam") or []:
        inputs = e.get("inputs") if isinstance(e, Mapping) else None
        buyers = inputs.get("segment_buyers") if isinstance(inputs, Mapping) else None
        if buyers:
            entries.append(
                {
                    "method": "bottom_up",
                    "formula_id": "som.bottom_up.v1",
                    "geography": e.get("geography"),
                    "inputs": {"reachable_customers": buyers},
                }
            )
    return entries


def _default_horizon(ctx: _Context) -> int:
    spec = ctx.estimate.spec if isinstance(ctx.estimate.spec, dict) else {}
    som = spec.get("som") if isinstance(spec.get("som"), dict) else {}
    try:
        return max(1, min(10, int((som or {}).get("horizon_years") or DEFAULT_SOM_HORIZON)))
    except (TypeError, ValueError):
        return DEFAULT_SOM_HORIZON


def _finish_derived(
    ctx: _Context,
    measure: str,
    runs: list[_MethodRun],
    parent: _Measure | None,
    problems: list[str],
) -> _Measure | None:
    if not runs:
        return None
    m = _Measure(measure, runs)
    problems.extend(r.note for r in runs if r.node is None and r.note)
    if not any(r.node for r in runs):
        return m
    priors = _priors(ctx, runs)
    try:
        tri = _triangulate(m, _target_year(ctx.estimate), priors)
    except InsufficientEvidence as exc:
        problems.append(f"{measure}: {exc}")
        return m
    if parent is not None and parent.grade is not None:
        m.grade = _derived_grade(tri, parent.measure, parent.grade, priors)
    else:
        m.grade = grade(tri, priors)
    return m


def _target_year(estimate: Estimate) -> int:
    if estimate.target_year:
        return int(estimate.target_year)
    spec = estimate.spec if isinstance(estimate.spec, dict) else {}
    try:
        return int(spec.get("target_year") or timezone.now().year)
    except (TypeError, ValueError):
        return timezone.now().year


def _priors(ctx: _Context, runs: list[_MethodRun]) -> dict[str, list[str]]:
    """Method → labels of the assumptions it uses that no fact supports: guesses, whoever typed
    them. The grade counts such a method as no better than tier C. An edit by a user changes the
    number, not the evidence: only a supporting fact anchors an assumption, so editing a share
    and writing a rationale does not lift the grade."""
    priors: dict[str, list[str]] = {}
    for run in runs:
        if run.node is None:
            continue
        for ref in sorted(_assumptions_used(run.node, ctx.nodes)):
            a = ctx.by_id.get(ref)
            if a is not None and not a.supporting_facts.exists():
                priors.setdefault(run.method, []).append(a.key)
    return priors


def _assumptions_used(node: NodeResult, registry: Mapping[str, NodeResult]) -> set[str]:
    used: set[str] = set()
    for _, value in node.inputs:
        if value.kind == "assumption":
            used.add(value.ref)
        elif value.kind == "node" and value.ref in registry:
            used |= _assumptions_used(registry[value.ref], registry)
    return used


def _unused_niche_shares(ctx: _Context, runs: list[_MethodRun]) -> list[str]:
    """Warn when a confirmed code mapping's niche share is not applied by any TAM method."""
    used: set[str] = set()
    for run in runs:
        if run.node is not None:
            used |= _assumptions_used(run.node, ctx.nodes)
    problems = []
    mappings = CodeMapping.objects.filter(
        estimate=ctx.estimate, confirmed=True, niche_share_assumption__isnull=False
    ).values_list("niche_share_assumption_id", "geography")
    for assumption_id, geography in mappings:
        a = ctx.by_id.get(str(assumption_id))
        if a is not None and str(assumption_id) not in used:
            problems.append(
                f"niche share assumption {a.key!r} ({geography}) is not used by any TAM method"
            )
    return problems


# --- persistence -------------------------------------------------------------------------------


class _Writer(LineageWriter):
    """LineageWriter that checks fact/assumption inputs against one prefetch per revision."""

    def __init__(self, estimate: Estimate, revision: int, registry: dict[str, NodeResult]) -> None:
        super().__init__(estimate, revision)
        self.registry = registry
        fact_ids = {v.ref for n in registry.values() for _, v in n.inputs if v.kind == "fact"}
        self.active_facts = {
            str(pk)
            for pk in Fact.objects.filter(pk__in=fact_ids, status=FactStatus.ACTIVE).values_list(
                "pk", flat=True
            )
        }
        self.own_assumptions = {
            str(pk)
            for pk in Assumption.objects.filter(estimate=estimate).values_list("pk", flat=True)
        }

    def _source_of(self, value: CalcValue) -> dict[str, Any]:
        if value.kind == "fact":
            if value.ref not in self.active_facts:
                raise CalcError(f"fact {value.ref} does not exist or is not active")
            return {"fact_id": value.ref}
        if value.kind == "assumption":
            if value.ref not in self.own_assumptions:
                raise CalcError(f"assumption {value.ref} does not belong to this estimate")
            return {"assumption_id": value.ref, "assumption_version": value.version}
        return super()._source_of(value)

    def write_tree(self, node: NodeResult) -> None:
        """Write a node after every node it uses (topological order)."""
        if node.key in self.nodes:
            return
        for _, value in node.inputs:
            if value.kind == "node" and value.ref not in self.nodes:
                self.write_tree(self.registry[value.ref])
        self.save_node(node)


def _run_notes(run: _MethodRun, reasons: Mapping[str, str], widened: set[str]) -> str:
    """The method run's own note plus why it carries no weight, or that its weight was blended
    into a range widened to span methods that disagree."""
    parts = [run.note] if run.note else []
    if run.method in reasons:
        parts.append(reasons[run.method])
    elif run.method in widened:
        parts.append(
            "the methods that carry weight disagree by more than 2×: the range spans all of them"
        )
    return " ".join(parts)


def _persist(
    estimate: Estimate, ctx: _Context, measures: list[_Measure]
) -> tuple[int, dict[str, EstimateResult]]:
    results: dict[str, EstimateResult] = {}
    with transaction.atomic():
        revision = new_revision(estimate)
        writer = _Writer(estimate, revision, ctx.nodes)
        for m in measures:
            tri = m.triangulation
            weights = {w.method: w.weight for w in tri.methods} if tri else {}
            reasons = {w.method: w.exclusion for w in tri.methods if w.exclusion} if tri else {}
            widened = {w.method for w in tri.methods if w.raw_weight > 0} if tri else set()
            for run in m.runs:
                if run.node is not None:
                    writer.write_tree(run.node)
                writer.save_method_run(
                    measure=m.measure,
                    method=run.method,
                    route=run.route,
                    formula_id=run.formula_id,
                    node=run.node,
                    weight=weights.get(run.method),
                    grade=m.grade.grade if (m.grade and run.node is not None) else None,
                    notes=_run_notes(run, reasons, widened if tri and tri.widened else set()),
                )
            if tri is not None and m.grade is not None:
                results[m.measure] = writer.save_result(
                    measure=m.measure,
                    triangulation=tri,
                    grade=m.grade,
                    currency=ctx.currency,
                    horizon_years=m.horizon_years,
                )
    return revision, results


# --- entry point -------------------------------------------------------------------------------


def run_calculation(estimate: Estimate) -> CalculationOutcome:
    """Compute TAM (+ SAM, SOM when configured) from the method plan on a new revision.

    Raises PlanError for a missing or malformed plan and InsufficientEvidence when no TAM
    method can set a central value; nothing is written in either case.
    """
    plan = _load_plan(estimate)
    problems: list[str] = []
    ctx = _Context(estimate, plan)

    groups = _parse_entries(plan.get("methods") or [], measure="TAM", route=None, problems=problems)
    tam_runs = [_compute_method(ctx, "TAM", method, entries) for method, entries in groups.items()]
    _check_coverage(groups, tam_runs)
    problems.extend(r.note for r in tam_runs if r.node is None and r.note)
    if not any(r.node for r in tam_runs):
        raise InsufficientEvidence(
            "no TAM method could be computed" + (": " + "; ".join(problems) if problems else "")
        )
    tam = _Measure("TAM", tam_runs)
    # InsufficientEvidence propagates: every computed method relies on tier D evidence.
    tam_priors = _priors(ctx, tam.runs)
    tam.grade = grade(_triangulate(tam, _target_year(estimate), tam_priors), tam_priors)
    measures = [tam]

    sam = _sam(ctx, plan, tam, problems)
    if sam is not None:
        measures.append(sam)
    setting = SomSetting.objects.filter(estimate=estimate).first()
    som = _som(ctx, plan, sam, setting, problems)
    if som is not None:
        measures.append(som)
    problems.extend(_unused_niche_shares(ctx, tam_runs))

    revision, results = _persist(estimate, ctx, measures)
    report = verify_lineage(estimate, revision)
    problems.extend(f"lineage: {p}" for p in report.problems)
    return CalculationOutcome(revision=revision, results=results, problems=problems, lineage=report)
