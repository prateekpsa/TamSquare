"""Lineage as W3C PROV-JSON: facts, assumptions and calc nodes are entities; each node's
formula evaluation is an activity that `used` its inputs and generated the node."""

from __future__ import annotations

import json
from typing import Any

from apps.exports.builders import ExportData
from core.decimal_utils import to_api


def _range(obj: Any, low: Any = None, base: Any = None, high: Any = None) -> dict[str, Any]:
    return {
        "tam:low": to_api(low if low is not None else obj.value_low),
        "tam:base": to_api(base if base is not None else obj.value_base),
        "tam:high": to_api(high if high is not None else obj.value_high),
    }


def build_prov(data: ExportData) -> dict[str, Any]:
    entity: dict[str, Any] = {}
    activity: dict[str, Any] = {}
    used: dict[str, Any] = {}
    generated: dict[str, Any] = {}
    for f, citation in data.cited_facts:
        entity[f"tam:fact/{f.pk}"] = {
            "prov:type": "tam:Fact",
            "prov:label": f.label,
            "prov:value": to_api(f.value),
            "tam:unit": f.unit,
            "tam:currency": f.currency,
            "tam:period": f.period_label,
            "tam:geography": f.geography,
            "tam:tier": f.tier,
            "tam:source": f.source.slug,
            "tam:source_url": f.source_url,
            "tam:citation": citation.text,
            "tam:retrieved_at": f.retrieved_at.isoformat(),
        }
    for u in data.assumptions:
        a = u.assumption
        entity[f"tam:assumption/{a.pk}/v{u.version}"] = {
            "prov:type": "tam:Assumption",
            "prov:label": a.label,
            "tam:key": a.key,
            "tam:unit": a.unit,
            "tam:currency": a.currency,
            "tam:version": u.version,
            "tam:rationale": u.rationale,
            **_range(a, u.low, u.base, u.high),
        }
    for n in data.nodes:
        node_id = f"tam:node/{n.pk}"
        act_id = f"tam:calc/{n.pk}"
        entity[node_id] = {
            "prov:type": "tam:CalcNode",
            "prov:label": n.label,
            "tam:key": n.key,
            "tam:unit": n.unit,
            "tam:currency": n.currency,
            **_range(n),
        }
        activity[act_id] = {
            "prov:type": "tam:FormulaEvaluation",
            "tam:formula_id": n.formula_id,
            "tam:expression": n.expression,
        }
        generated[f"_:gen/{n.pk}"] = {"prov:entity": node_id, "prov:activity": act_id}
    for i in data.inputs:
        if i.fact_id:
            ref = f"tam:fact/{i.fact_id}"
        elif i.assumption is not None:
            ref = (
                f"tam:assumption/{i.assumption_id}/v{i.assumption_version or i.assumption.version}"
            )
        else:
            ref = f"tam:node/{i.input_node_id}"
        used[f"_:use/{i.pk}"] = {
            "prov:activity": f"tam:calc/{i.node_id}",
            "prov:entity": ref,
            "prov:role": i.role,
        }
    return {
        "prefix": {"tam": "urn:tamsquare:", "prov": "http://www.w3.org/ns/prov#"},
        "tam:estimate": {
            "id": str(data.estimate.pk),
            "revision": data.revision,
            "question": data.estimate.question,
            "results": [
                {"measure": r.measure, "currency": r.currency, "grade": r.grade, **_range(r)}
                for r in data.results
            ],
        },
        "entity": entity,
        "activity": activity,
        "used": used,
        "wasGeneratedBy": generated,
    }


def build_prov_json(data: ExportData) -> bytes:
    return json.dumps(build_prov(data), indent=2, ensure_ascii=False).encode()
