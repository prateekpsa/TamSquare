"""/api/v1/taxonomy/* (api_contracts.md §6)."""

from __future__ import annotations

from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.taxonomy.models import ClassificationSystem, IndustryCode
from apps.taxonomy.services import crosswalk, search_codes
from core.permissions import HasAnyRole


class SearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=500)
    system = serializers.SlugField(max_length=40, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=50, default=10)


def _code_ref(code: IndustryCode) -> dict[str, Any]:
    return {"system": code.system.slug, "code": code.code, "title": code.title, "level": code.level}


class CodeSearchView(APIView):
    permission_classes = [HasAnyRole]

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, required=True),
            OpenApiParameter("system", str),
            OpenApiParameter("limit", int),
        ]
    )
    def get(self, request: Request) -> Response:
        params = SearchQuerySerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        data = params.validated_data
        system = data.get("system")
        if system and not ClassificationSystem.objects.filter(slug=system).exists():
            raise serializers.ValidationError({"system": ["Unknown classification system."]})
        matches = search_codes(data["q"], system, data["limit"])
        return Response(
            {"results": [{**_code_ref(m.code), "score": f"{m.score:.3f}"} for m in matches]}
        )


class CodeDetailView(APIView):
    permission_classes = [HasAnyRole]

    def get(self, request: Request, system: str, code: str) -> Response:
        obj = (
            IndustryCode.objects.select_related("system", "parent__system")
            .filter(system__slug=system, code=code)
            .first()
        )
        if obj is None:
            raise NotFound()
        children = obj.children.select_related("system").order_by("code")
        return Response(
            {
                **_code_ref(obj),
                "description": obj.description,
                "parent": _code_ref(obj.parent) if obj.parent else None,
                "children": [_code_ref(c) for c in children],
                "concordances": [
                    {
                        **_code_ref(c.to_code),
                        "relation": c.relation,
                        "weight": f"{c.weight:f}" if c.weight is not None else None,
                        "source_url": c.source_url,
                    }
                    for c in crosswalk(obj)
                ],
            }
        )
