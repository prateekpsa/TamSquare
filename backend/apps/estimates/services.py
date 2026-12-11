"""Estimate service layer (api_contracts.md §4): create, confirm codes, cancel, edits.

Views and the agent call these; they enforce state rules and write the audit log. Permission
checks (who may view or edit) happen in the views before these run.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q, QuerySet
from pydantic import ValidationError as PydanticValidationError
from rest_framework import status
from rest_framework.exceptions import ValidationError

from apps.audit.services import record_event
from apps.estimates import events
from apps.estimates.models import (
    CodeMapping,
    Estimate,
    EstimateEvent,
    EstimateStatus,
    EstimateStep,
    Narrative,
    ProposedBy,
    SamSegment,
    SomSetting,
    StepName,
)
from apps.ledger import services as ledger
from apps.ledger.models import Assumption, AssumptionOrigin
from apps.taxonomy.models import IndustryCode
from core.exceptions import ApiError, InvalidState
from core.models import Confidentiality
from core.roles import is_admin, roles_of

CANCELLABLE = frozenset(
    {
        EstimateStatus.QUEUED,
        EstimateStatus.PARSING,
        EstimateStatus.AWAITING_CONFIRMATION,
        EstimateStatus.RUNNING,
    }
)
# Assumption, SAM and SOM edits recalculate a finished estimate.
EDITABLE = frozenset({EstimateStatus.COMPLETED})


# --- Visibility ----------------------------------------------------------------------------


def visible_estimates(user: Any) -> QuerySet[Estimate]:
    """Own estimates, shared ones (`public`/`internal`), and everything for admins."""
    qs = Estimate.objects.select_related("created_by")
    if not roles_of(user):
        return qs.none()
    if is_admin(user):
        return qs
    return qs.filter(Q(created_by=user) | ~Q(confidentiality=Confidentiality.CONFIDENTIAL))


# --- Background work (lazy imports: apps.agent.tasks and apps.calc.pipeline are optional) ---


def _enqueue(task_name: str, estimate_id: str) -> None:
    import importlib

    tasks = importlib.import_module("apps.agent.tasks")
    getattr(tasks, task_name).delay(estimate_id)


def _enqueue_on_commit(task_name: str, estimate: Estimate) -> None:
    estimate_id = str(estimate.pk)
    transaction.on_commit(lambda: _enqueue(task_name, estimate_id))


def _calculate(estimate: Estimate) -> Any:
    from apps.calc.pipeline import run_calculation

    return run_calculation(estimate)


def recalculate(estimate: Estimate, *, user: Any, reason: str) -> Estimate:
    """Run the calculation synchronously for a new revision (Contract 4).

    Raises InvalidState if the evidence no longer supports a result; the caller's transaction
    then rolls back the edit that triggered it.
    """
    from apps.calc.engine import CalcError
    from apps.calc.triangulate import InsufficientEvidence

    try:
        _calculate(estimate)
    except InsufficientEvidence:
        raise InvalidState("Not enough evidence to calculate with these settings.") from None
    except CalcError as exc:
        raise InvalidState(f"The calculation failed: {str(exc)[:200]}") from None
    estimate.refresh_from_db()
    # The narrative describes an older revision until the agent writes a new one.
    Narrative.objects.filter(estimate=estimate, stale=False).update(stale=True)
    _enqueue_on_commit("regenerate_narrative", estimate)
    events.publish(
        estimate.pk, "results_ready", {"revision": estimate.current_revision, "reason": reason}
    )
    return estimate


# --- Create / confirm / cancel -------------------------------------------------------------


class TooManyActiveEstimates(ApiError):
    """security.md §11: at most N estimates in progress per user (429, Retry-After)."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "rate_limited"
    default_detail = (
        "You have too many estimates in progress. Wait for one to finish or cancel one."
    )
    wait = 60  # seconds; the exception handler sends it as Retry-After


def _check_active_limit(user: Any) -> None:
    """Call inside the create transaction. Locks the user row so parallel creates count in turn."""
    limit = int(getattr(settings, "MAX_ACTIVE_ESTIMATES_PER_USER", 3))
    type(user).objects.select_for_update().filter(pk=user.pk).first()
    active = Estimate.objects.filter(created_by=user, status__in=CANCELLABLE).count()
    if active >= limit:
        raise TooManyActiveEstimates()


def create_estimate(
    *,
    user: Any,
    question: str,
    confidentiality: str = Confidentiality.INTERNAL,
    request: Any = None,
) -> Estimate:
    """Create a queued estimate and enqueue the agent run after commit."""
    question = question.strip()
    if not 10 <= len(question) <= 2000:
        raise ValidationError({"question": ["Must be between 10 and 2000 characters."]})
    if confidentiality not in Confidentiality.values:
        raise ValidationError({"confidentiality": ["Unknown confidentiality."]})
    with transaction.atomic():
        _check_active_limit(user)
        estimate = Estimate.objects.create(
            question=question,
            confidentiality=confidentiality,
            created_by=user,
            status=EstimateStatus.QUEUED,
        )
        events.publish(estimate.pk, "status_changed", {"status": EstimateStatus.QUEUED})
        record_event(
            "estimate.created",
            "estimate",
            str(estimate.pk),
            actor=user,
            request=request,
            data={"confidentiality": confidentiality},
        )
        _enqueue_on_commit("run_estimate", estimate)
    return estimate


_SPEC_FIELDS_HIDDEN = frozenset({"search_terms"})


def market_spec_fields() -> list[str]:
    from apps.agent.llm.schemas import MarketSpec

    return list(MarketSpec.model_fields)


def _apply_spec_overrides(estimate: Estimate, overrides: dict[str, Any] | None) -> None:
    from apps.agent.llm.schemas import MarketSpec

    if not overrides:
        return
    allowed = set(MarketSpec.model_fields)
    unknown = sorted(set(overrides) - allowed)
    if unknown:
        raise ValidationError({"spec_overrides": [f"Unknown fields: {', '.join(unknown)}."]})
    spec = dict(estimate.spec or {})
    merged = {k: v for k, v in {**spec, **overrides}.items() if k in allowed}
    try:
        validated = MarketSpec.model_validate(merged)
    except PydanticValidationError as exc:
        details = {
            ".".join(str(p) for p in err["loc"]) or "spec": [err["msg"]] for err in exc.errors()
        }
        raise ValidationError({"spec_overrides": details}) from None
    estimate.spec = {**spec, **validated.model_dump(mode="json")}
    estimate.target_year = validated.target_year
    estimate.currency = validated.currency


def _resolve_codes(mappings: list[dict[str, Any]]) -> list[tuple[dict[str, Any], IndustryCode]]:
    resolved: list[tuple[dict[str, Any], IndustryCode]] = []
    errors: dict[str, list[str]] = {}
    for index, item in enumerate(mappings):
        code = (
            IndustryCode.objects.select_related("system")
            .filter(system__slug=item["system"], code=item["code"])
            .first()
        )
        if code is None:
            errors[str(index)] = [f"Unknown code {item['system']}:{item['code']}."]
        else:
            resolved.append((item, code))
    if errors:
        raise ValidationError({"mappings": errors})
    return resolved


def confirm_codes(
    *,
    estimate: Estimate,
    user: Any,
    mappings: list[dict[str, Any]],
    spec_overrides: dict[str, Any] | None = None,
    request: Any = None,
) -> Estimate:
    """Confirm the industry codes (and optional spec edits), then resume the agent.

    `mappings`: [{"geography", "system", "code", "is_niche"}]. Listed codes become the
    confirmed set; other proposals stay on record, unconfirmed.
    """
    if not mappings:
        raise ValidationError({"mappings": ["Confirm at least one code."]})
    resolved = _resolve_codes(mappings)
    with transaction.atomic():
        locked = Estimate.objects.select_for_update().get(pk=estimate.pk)
        if locked.status != EstimateStatus.AWAITING_CONFIRMATION:
            raise InvalidState("Codes can be confirmed only while the estimate awaits them.")
        _apply_spec_overrides(locked, spec_overrides)
        locked.save(update_fields=["spec", "target_year", "currency", "updated_at"])
        confirmed_ids = []
        for item, code in resolved:
            geography = str(item["geography"]).upper()
            is_niche = bool(item.get("is_niche", False))
            mapping = CodeMapping.objects.filter(
                estimate=locked, industry_code=code, geography=geography
            ).first()
            if mapping is None:
                mapping = CodeMapping(
                    estimate=locked,
                    industry_code=code,
                    geography=geography,
                    confidence=Decimal("1"),
                    proposed_by=ProposedBy.USER,
                )
            mapping.is_niche = is_niche
            if not is_niche:
                mapping.niche_share_assumption = None
            mapping.confirmed = True
            mapping.confirmed_by = user
            mapping.save()
            confirmed_ids.append(mapping.pk)
        CodeMapping.objects.filter(estimate=locked).exclude(pk__in=confirmed_ids).update(
            confirmed=False, confirmed_by=None
        )
        events.set_status(locked, EstimateStatus.RUNNING)
        record_event(
            "estimate.codes_confirmed",
            "estimate",
            str(locked.pk),
            actor=user,
            request=request,
            data={
                "codes": [
                    f"{item['geography']}:{code.system.slug}:{code.code}" for item, code in resolved
                ],
                "spec_overrides": sorted(spec_overrides or {}),
            },
        )
        _enqueue_on_commit("resume_estimate", locked)
    return locked


def cancel_estimate(*, estimate: Estimate, user: Any, request: Any = None) -> Estimate:
    """Allowed from queued, parsing, awaiting_confirmation and running; else 409."""
    with transaction.atomic():
        locked = Estimate.objects.select_for_update().get(pk=estimate.pk)
        if locked.status not in CANCELLABLE:
            raise InvalidState(f"An estimate that is {locked.status} cannot be cancelled.")
        previous = locked.status
        events.set_status(locked, EstimateStatus.CANCELLED)
        record_event(
            "estimate.cancelled",
            "estimate",
            str(locked.pk),
            actor=user,
            request=request,
            data={"previous_status": previous},
        )
    return locked


class RetryLimitReached(InvalidState):
    default_code = "retry_limit_reached"
    default_detail = "This estimate has been retried the maximum number of times. Create a new one."


def max_retries() -> int:
    return int(getattr(settings, "MAX_ESTIMATE_RETRIES", 3))


def retry_count(estimate: Estimate) -> int:
    """Retries so far: one `retried` progress event is stored per retry."""
    return EstimateEvent.objects.filter(estimate=estimate, event_type="retried").count()


def _status_for_retry(estimate: Estimate) -> str:
    """Where the run was when it failed, so the status matches the step it resumes at.

    parse_question sets `parsing` itself when the status is `queued`; once the codes were
    confirmed (await_confirmation started) the run is `running`.
    """
    reached = set(EstimateStep.objects.filter(estimate=estimate).values_list("step", flat=True))
    if StepName.AWAIT_CONFIRMATION in reached:
        return EstimateStatus.RUNNING
    if StepName.MAP_CODES in reached:
        return EstimateStatus.PARSING
    return EstimateStatus.QUEUED


def retry_estimate(*, estimate: Estimate, user: Any, request: Any = None) -> Estimate:
    """Re-run a `failed` estimate (else 409), at most `MAX_ESTIMATE_RETRIES` times.

    The worker resumes from the checkpoint taken before the failed step, or restarts the whole
    graph when no usable checkpoint exists (apps.agent.tasks.retry_graph). Confidentiality,
    question and everything already stored stay as they are, so LLM routing is unchanged.
    """
    with transaction.atomic():
        locked = Estimate.objects.select_for_update().get(pk=estimate.pk)
        if locked.status != EstimateStatus.FAILED:
            raise InvalidState(f"An estimate that is {locked.status} cannot be retried.")
        attempt = retry_count(locked) + 1
        if attempt > max_retries():
            raise RetryLimitReached()
        _check_active_limit(locked.created_by)
        previous_error = locked.error_code
        events.publish(
            locked.pk, "retried", {"attempt": attempt, "previous_error_code": previous_error}
        )
        events.set_status(locked, _status_for_retry(locked))
        # After the status change: a failed estimate must keep its error code (DB constraint).
        locked.error_code = None
        locked.save(update_fields=["error_code", "updated_at"])
        record_event(
            "estimate.retried",
            "estimate",
            str(locked.pk),
            actor=user,
            request=request,
            data={"attempt": attempt, "previous_error_code": previous_error},
        )
        _enqueue_on_commit("retry_estimate", locked)
    return locked


# --- Edits that recalculate ----------------------------------------------------------------


def _require_editable(estimate: Estimate) -> Estimate:
    locked = Estimate.objects.select_for_update().get(pk=estimate.pk)
    if locked.status not in EDITABLE:
        raise InvalidState("Settings can be changed once the estimate has completed.")
    return locked


def _range_of(assumption: Assumption | None) -> dict[str, str | None] | None:
    """Audit form of an assumption's values: strings, since the audit data is JSON."""
    if assumption is None:
        return None
    return {
        "low": str(assumption.value_low),
        "base": str(assumption.value_base),
        "high": str(assumption.value_high),
        "currency": assumption.currency,
    }


def _check_range(unit: str, low: Decimal, base: Decimal, high: Decimal, field: str) -> None:
    if not low <= base <= high:
        raise ValidationError({field: ["Range must satisfy low ≤ base ≤ high."]})
    if unit == "percent" and (low < 0 or high > 100):
        raise ValidationError({field: ["Percent values must be within 0–100."]})


def update_assumption(
    *,
    estimate: Estimate,
    assumption: Assumption,
    expected_version: int,
    low: Decimal,
    base: Decimal,
    high: Decimal,
    rationale: str,
    user: Any,
    request: Any = None,
) -> tuple[Assumption, Estimate]:
    """If-Match edit (412 on mismatch), then a synchronous recalculation."""
    with transaction.atomic():
        locked = _require_editable(estimate)
        _check_range(assumption.unit, low, base, high, "range")
        old = _range_of(Assumption.objects.filter(pk=assumption.pk).first())
        updated = ledger.update_assumption(
            assumption.pk,
            expected_version=expected_version,
            low=low,
            base=base,
            high=high,
            rationale=rationale,
            user=user,
        )
        record_event(
            "assumption.updated",
            "assumption",
            str(updated.pk),
            actor=user,
            request=request,
            data={
                "estimate_id": str(locked.pk),
                "key": updated.key,
                "version": updated.version,
                "old": old,
                "new": _range_of(updated),
            },
        )
        locked = recalculate(locked, user=user, reason="assumption_updated")
    return updated, locked


def _upsert_assumption(
    *,
    estimate: Estimate,
    current: Assumption | None,
    key: str,
    label: str,
    unit: str,
    values: tuple[Decimal, Decimal, Decimal],
    currency: str | None,
    rationale: str,
    user: Any,
) -> Assumption:
    low, base, high = values
    if current is None:
        current = Assumption.objects.filter(estimate=estimate, key=key).first()
    if current is None:
        return ledger.create_assumption(
            estimate=estimate,
            key=key,
            label=label,
            unit=unit,
            low=low,
            base=base,
            high=high,
            rationale=rationale,
            origin=AssumptionOrigin.USER,
            currency=currency,
            user=user,
        )
    if (current.value_low, current.value_base, current.value_high) == (low, base, high) and (
        currency is None or current.currency == currency
    ):
        return current
    if currency is not None and current.currency != currency:
        current.currency = currency
        current.save(update_fields=["currency", "updated_at"])
    return ledger.update_assumption(
        current.pk,
        expected_version=current.version,
        low=low,
        base=base,
        high=high,
        rationale=rationale,
        user=user,
    )


def _default_rationale(user: Any, what: str) -> str:
    return f"Set by {getattr(user, 'display_name', '') or 'a user'} in the {what}."


def set_sam_segments(
    *, estimate: Estimate, user: Any, segments: list[dict[str, Any]], request: Any = None
) -> Estimate:
    """Replace the SAM segment filters; recalculate.

    Each segment: {"dimension", "values", optional "share": {low, base, high}, optional
    "rationale"}. A share becomes (or updates) the percent assumption `sam_share_<dimension>`
    used by the top-down SAM route; without one, an existing share is kept.
    """
    with transaction.atomic():
        locked = _require_editable(estimate)
        old = _sam_state(locked)
        keep: list[str] = []
        for seg in segments:
            dimension = seg["dimension"]
            keep.append(dimension)
            row = SamSegment.objects.filter(estimate=locked, dimension=dimension).first()
            if row is None:
                row = SamSegment(estimate=locked, dimension=dimension)
            row.values = list(seg["values"])
            share = seg.get("share")
            if share is not None:
                _check_range("percent", share["low"], share["base"], share["high"], "segments")
                row.share_assumption = _upsert_assumption(
                    estimate=locked,
                    current=row.share_assumption,
                    key=f"sam_share_{dimension}",
                    label=f"Serviceable share by {dimension.replace('_', ' ')}",
                    unit="percent",
                    values=(share["low"], share["base"], share["high"]),
                    currency=None,
                    rationale=seg.get("rationale") or _default_rationale(user, "SAM settings"),
                    user=user,
                )
            row.save()
        SamSegment.objects.filter(estimate=locked).exclude(dimension__in=keep).delete()
        spec = dict(locked.spec or {})
        spec["sam_segments"] = [
            {"dimension": s["dimension"], "values": s["values"]} for s in segments
        ]
        locked.spec = spec
        locked.save(update_fields=["spec", "updated_at"])
        record_event(
            "estimate.sam_segments_updated",
            "estimate",
            str(locked.pk),
            actor=user,
            request=request,
            data={"dimensions": keep, "old": old, "new": _sam_state(locked)},
        )
        locked = recalculate(locked, user=user, reason="sam_segments_updated")
    return locked


def _sam_state(estimate: Estimate) -> list[dict[str, Any]]:
    rows = SamSegment.objects.filter(estimate=estimate).select_related("share_assumption")
    return [
        {"dimension": r.dimension, "values": r.values, "share": _range_of(r.share_assumption)}
        for r in rows.order_by("dimension")
    ]


def _som_state(estimate: Estimate) -> dict[str, Any] | None:
    setting = SomSetting.objects.filter(estimate=estimate).first()
    if setting is None:
        return None
    state: dict[str, Any] = {"horizon_years": setting.horizon_years}
    for field, (attr, *_rest) in _SOM_ASSUMPTIONS.items():
        state[field] = _range_of(getattr(setting, attr))
    return state


_SOM_ASSUMPTIONS: dict[str, tuple[str, str, str, str]] = {
    # request field → (SomSetting FK attribute, assumption key, label, unit)
    "share": ("share_assumption", "som_share", "Share achievable within the horizon", "percent"),
    "conversion_rate": (
        "conversion_assumption",
        "som_conversion_rate",
        "Conversion rate within the horizon",
        "percent",
    ),
    "revenue_per_customer": (
        "revenue_per_customer_assumption",
        "som_revenue_per_customer",
        "Annual revenue per customer",
        "money",
    ),
}


def set_som_settings(
    *, estimate: Estimate, user: Any, settings_data: dict[str, Any], request: Any = None
) -> Estimate:
    """Create or update the SOM horizon and its assumptions; recalculate."""
    with transaction.atomic():
        locked = _require_editable(estimate)
        old = _som_state(locked)
        setting, _ = SomSetting.objects.get_or_create(estimate=locked)
        setting.horizon_years = settings_data["horizon_years"]
        rationale = settings_data.get("rationale") or _default_rationale(user, "SOM settings")
        for field, (attr, key, label, unit) in _SOM_ASSUMPTIONS.items():
            values = settings_data.get(field)
            if values is None:
                continue
            currency = values.get("currency") if unit == "money" else None
            if unit == "money" and not currency:
                currency = locked.currency
            _check_range(unit, values["low"], values["base"], values["high"], field)
            assumption = _upsert_assumption(
                estimate=locked,
                current=getattr(setting, attr),
                key=key,
                label=label,
                unit=unit,
                values=(values["low"], values["base"], values["high"]),
                currency=currency,
                rationale=rationale,
                user=user,
            )
            setattr(setting, attr, assumption)
        setting.save()
        spec = dict(locked.spec or {})
        spec["som"] = {**(spec.get("som") or {}), "horizon_years": setting.horizon_years}
        locked.spec = spec
        locked.save(update_fields=["spec", "updated_at"])
        record_event(
            "estimate.som_settings_updated",
            "estimate",
            str(locked.pk),
            actor=user,
            request=request,
            data={
                "horizon_years": setting.horizon_years,
                "fields": sorted(f for f in _SOM_ASSUMPTIONS if settings_data.get(f)),
                "old": old,
                "new": _som_state(locked),
            },
        )
        locked = recalculate(locked, user=user, reason="som_settings_updated")
    return locked
