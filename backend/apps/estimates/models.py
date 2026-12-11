"""Estimates, their steps, code mappings, SAM/SOM settings, method runs and the lineage graph
(database_schema.md §3.5)."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import Coalesce, Length
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual

from core.models import (
    Confidentiality,
    FactUnit,
    Grade,
    Measure,
    Method,
    Route,
    TimeStampedModel,
    UUIDModel,
    choices_check,
    currency_check,
    currency_field,
    decimal_field,
    nullable_choices_check,
    ordered_range_check,
)


class EstimateStatus(models.TextChoices):
    QUEUED = "queued"
    PARSING = "parsing"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepName(models.TextChoices):
    PARSE_QUESTION = "parse_question"
    MAP_CODES = "map_codes"
    AWAIT_CONFIRMATION = "await_confirmation"
    PLAN_METHODS = "plan_methods"
    FETCH_OFFICIAL = "fetch_official"
    GATHER_EVIDENCE = "gather_evidence"
    PROPOSE_ASSUMPTIONS = "propose_assumptions"
    CALCULATE = "calculate"
    TRIANGULATE_AND_GRADE = "triangulate_and_grade"
    WRITE_REPORT = "write_report"


class StepStatus(models.TextChoices):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class MethodRunStatus(models.TextChoices):
    SUCCEEDED = "succeeded"
    INSUFFICIENT_DATA = "insufficient_data"
    FAILED = "failed"


class ProposedBy(models.TextChoices):
    AGENT = "agent"
    USER = "user"


class SegmentDimension(models.TextChoices):
    GEOGRAPHY = "geography"
    SIZE_CLASS = "size_class"
    INDUSTRY_CODE = "industry_code"
    CHANNEL = "channel"
    CUSTOM = "custom"


class Estimate(UUIDModel):
    question = models.TextField()
    spec = models.JSONField(null=True, blank=True)
    status = models.CharField(
        max_length=30, choices=EstimateStatus.choices, default=EstimateStatus.QUEUED
    )
    confidentiality = models.CharField(
        max_length=20, choices=Confidentiality.choices, default=Confidentiality.INTERNAL
    )
    target_year = models.SmallIntegerField(null=True, blank=True)
    currency = currency_field(default="USD")
    current_revision = models.IntegerField(default=0)
    error_code = models.CharField(max_length=50, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="estimates"
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    langgraph_thread_id = models.CharField(max_length=100, unique=True, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(GreaterThanOrEqual(Length("question"), 10))
                & Q(LessThanOrEqual(Length("question"), 2000)),
                name="estimate_question_length",
            ),
            choices_check("status", EstimateStatus, "estimate_status_valid"),
            choices_check("confidentiality", Confidentiality, "estimate_confidentiality_valid"),
            currency_check("currency", "estimate_currency_iso"),
            models.CheckConstraint(
                condition=Q(target_year__isnull=True)
                | Q(target_year__gte=2000, target_year__lte=2100),
                name="estimate_target_year_range",
            ),
            models.CheckConstraint(
                condition=~Q(status="failed") | Q(error_code__isnull=False),
                name="estimate_failed_has_error_code",
            ),
            models.CheckConstraint(
                condition=~Q(status="completed") | Q(completed_at__isnull=False),
                name="estimate_completed_has_time",
            ),
        ]
        indexes = [
            models.Index(fields=["created_by", "-created_at"], name="estimate_owner_recent_idx"),
            models.Index(
                fields=["status"],
                name="estimate_active_status_idx",
                condition=Q(status__in=["queued", "parsing", "running"]),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.id} {self.question[:60]}"


class EstimateStep(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="steps")
    step = models.CharField(max_length=30, choices=StepName.choices)
    attempt = models.SmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=StepStatus.choices)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    detail = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["estimate", "step", "attempt"], name="estimatestep_attempt_uniq"
            ),
            choices_check("step", StepName, "estimatestep_step_valid"),
            choices_check("status", StepStatus, "estimatestep_status_valid"),
        ]


class EstimateEvent(models.Model):
    """Persisted progress event (api_contracts.md §4.5). The id is the SSE event id, so a client
    reconnecting with Last-Event-ID receives every later event. Heartbeats are not stored."""

    id = models.BigAutoField(primary_key=True)
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="events")
    event_type = models.CharField(max_length=40)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["estimate", "id"], name="estimateevent_stream_idx")]

    def __str__(self) -> str:
        return f"{self.estimate_id} #{self.id} {self.event_type}"


class CodeMapping(UUIDModel):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="code_mappings")
    industry_code = models.ForeignKey(
        "taxonomy.IndustryCode", on_delete=models.PROTECT, related_name="mappings"
    )
    geography = models.CharField(max_length=10)
    confidence = models.DecimalField(max_digits=4, decimal_places=3)
    niche_share_assumption = models.ForeignKey(
        "ledger.Assumption", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    proposed_by = models.CharField(max_length=10, choices=ProposedBy.choices)
    # The market is a niche inside this code, so a niche share applies (api_contracts.md §4.6).
    is_niche = models.BooleanField(default=False)
    confirmed = models.BooleanField(default=False)
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["estimate", "industry_code", "geography"], name="codemapping_uniq"
            ),
            models.CheckConstraint(
                condition=Q(confidence__gte=0, confidence__lte=1),
                name="codemapping_confidence_range",
            ),
            choices_check("proposed_by", ProposedBy, "codemapping_proposed_by_valid"),
            models.CheckConstraint(
                condition=Q(confirmed=False) | Q(confirmed_by__isnull=False),
                name="codemapping_confirmed_has_user",
            ),
        ]


class SamSegment(TimeStampedModel):
    id = models.BigAutoField(primary_key=True)
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="sam_segments")
    dimension = models.CharField(max_length=30, choices=SegmentDimension.choices)
    values = models.JSONField()
    share_assumption = models.ForeignKey(
        "ledger.Assumption", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["estimate", "dimension"], name="samsegment_uniq"),
            choices_check("dimension", SegmentDimension, "samsegment_dimension_valid"),
        ]


class SomSetting(TimeStampedModel):
    estimate = models.OneToOneField(
        Estimate, primary_key=True, on_delete=models.CASCADE, related_name="som_setting"
    )
    horizon_years = models.SmallIntegerField(default=3)
    share_assumption = models.ForeignKey(
        "ledger.Assumption", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    conversion_assumption = models.ForeignKey(
        "ledger.Assumption", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    revenue_per_customer_assumption = models.ForeignKey(
        "ledger.Assumption", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(horizon_years__gte=1, horizon_years__lte=10),
                name="somsetting_horizon_range",
            ),
        ]


class CalcNode(UUIDModel):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="calc_nodes")
    revision = models.IntegerField()
    key = models.CharField(max_length=100)
    label = models.CharField(max_length=300)
    formula_id = models.CharField(max_length=50)
    expression = models.CharField(max_length=500)
    unit = models.CharField(max_length=20, choices=FactUnit.choices)
    currency = currency_field(null=True, blank=True)
    value_low = decimal_field()
    value_base = decimal_field()
    value_high = decimal_field()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["estimate", "revision", "key"], name="calcnode_key_uniq"
            ),
            choices_check("unit", FactUnit, "calcnode_unit_valid"),
            ordered_range_check("value", "calcnode_range_ordered"),
            currency_check("currency", "calcnode_currency_iso"),
        ]


class CalcInput(models.Model):
    id = models.BigAutoField(primary_key=True)
    node = models.ForeignKey(CalcNode, on_delete=models.CASCADE, related_name="inputs")
    role = models.CharField(max_length=50)
    fact = models.ForeignKey(
        "ledger.Fact", null=True, blank=True, on_delete=models.PROTECT, related_name="calc_inputs"
    )
    assumption = models.ForeignKey(
        "ledger.Assumption",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="calc_inputs",
    )
    assumption_version = models.IntegerField(null=True, blank=True)
    input_node = models.ForeignKey(
        CalcNode, null=True, blank=True, on_delete=models.CASCADE, related_name="used_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(fact__isnull=False, assumption__isnull=True, input_node__isnull=True)
                    | Q(fact__isnull=True, assumption__isnull=False, input_node__isnull=True)
                    | Q(fact__isnull=True, assumption__isnull=True, input_node__isnull=False)
                ),
                name="calcinput_exactly_one_source",
            ),
            models.CheckConstraint(
                condition=Q(assumption__isnull=True) | Q(assumption_version__isnull=False),
                name="calcinput_assumption_has_version",
            ),
            models.CheckConstraint(
                condition=Q(input_node__isnull=True) | ~Q(input_node=F("node")),
                name="calcinput_not_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.role} → node {self.node_id}"


class MethodRun(UUIDModel):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="method_runs")
    revision = models.IntegerField()
    measure = models.CharField(max_length=3, choices=Measure.choices)
    method = models.CharField(max_length=20, choices=Method.choices)
    route = models.CharField(max_length=20, choices=Route.choices, null=True, blank=True)
    formula_id = models.CharField(max_length=50)
    status = models.CharField(max_length=20, choices=MethodRunStatus.choices)
    value_low = decimal_field(null=True, blank=True)
    value_base = decimal_field(null=True, blank=True)
    value_high = decimal_field(null=True, blank=True)
    weight = models.DecimalField(max_digits=6, decimal_places=5, null=True, blank=True)
    grade = models.CharField(max_length=1, choices=Grade.choices, null=True, blank=True)
    output_node = models.ForeignKey(
        CalcNode, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    notes = models.TextField(default="", blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                F("estimate"),
                F("revision"),
                F("measure"),
                F("method"),
                Coalesce(F("route"), Value("")),
                name="methodrun_uniq",
            ),
            choices_check("measure", Measure, "methodrun_measure_valid"),
            choices_check("method", Method, "methodrun_method_valid"),
            nullable_choices_check("route", Route, "methodrun_route_valid"),
            choices_check("status", MethodRunStatus, "methodrun_status_valid"),
            nullable_choices_check("grade", Grade, "methodrun_grade_valid"),
            models.CheckConstraint(
                condition=Q(measure="TAM") | Q(route__isnull=False),
                name="methodrun_route_for_sam_som",
            ),
            ordered_range_check("value", "methodrun_range_ordered", nullable=True),
            models.CheckConstraint(
                condition=~Q(status="succeeded") | Q(value_base__isnull=False),
                name="methodrun_succeeded_has_value",
            ),
            # database_schema.md §3.5: values are NULL unless the run succeeded.
            models.CheckConstraint(
                condition=Q(status="succeeded")
                | Q(value_low__isnull=True, value_base__isnull=True, value_high__isnull=True),
                name="methodrun_values_only_when_succeeded",
            ),
            models.CheckConstraint(
                condition=Q(weight__isnull=True) | Q(weight__gte=0, weight__lte=1),
                name="methodrun_weight_range",
            ),
        ]


class EstimateResult(UUIDModel):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="results")
    revision = models.IntegerField()
    measure = models.CharField(max_length=3, choices=Measure.choices)
    value_low = decimal_field()
    value_base = decimal_field()
    value_high = decimal_field()
    currency = currency_field()
    grade = models.CharField(max_length=1, choices=Grade.choices)
    horizon_years = models.SmallIntegerField(null=True, blank=True)
    divergence_flag = models.BooleanField(default=False)
    divergence_driver = models.CharField(max_length=300, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["estimate", "revision", "measure"], name="estimateresult_uniq"
            ),
            choices_check("measure", Measure, "estimateresult_measure_valid"),
            choices_check("grade", Grade, "estimateresult_grade_valid"),
            ordered_range_check("value", "estimateresult_range_ordered"),
            currency_check("currency", "estimateresult_currency_iso"),
            models.CheckConstraint(
                condition=~Q(measure="SOM") | Q(horizon_years__isnull=False),
                name="estimateresult_som_has_horizon",
            ),
        ]


class Narrative(UUIDModel):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="narratives")
    revision = models.IntegerField()
    template_text = models.TextField()
    validated = models.BooleanField()
    stale = models.BooleanField(default=False)
    model_name = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["estimate", "revision"], name="narrative_uniq"),
            models.CheckConstraint(condition=Q(validated=True), name="narrative_only_validated"),
        ]
