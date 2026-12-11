"""One value-chain stage per product (deterministic, no AI).

Seller industry codes are often different layers of the SAME value chain: the manufacturer of
a good, the wholesaler that resells it and the retailer that sells it on all book the same
goods as revenue (a retailer's revenue is the producer's output plus a markup). Adding their
revenues counts the same dollars two or three times, so supply_side keeps ONE stage.

The stage of each seller code comes from the code mapper (map_codes.v3: `stage`), kept in
Estimate.spec["seller_stages"]; a code without a stage falls back to what its title says
(wholesale / retail). The earliest stage present wins: producer, then distributor, then
retailer, then service (work done around the product, such as integration or installation,
that does not make it). Codes of the winning stage are still summed: two producer industries
are complementary, not layers of one chain. A code of unknown stage ranks with the producer
stage (nothing says it resells), and every exclusion is returned as a note.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

STAGES = ("producer", "distributor", "retailer", "service")
# Earlier = closer to the product's origin = less resale markup in its revenue.
STAGE_RANK = {stage: rank for rank, stage in enumerate(STAGES)}
UNSPECIFIED = "unspecified"
STAGE_LABEL = {
    "producer": "makes or provides the product itself",
    "distributor": "wholesale: resells goods made by others",
    "retailer": "retail: resells goods made by others to end users",
    "service": "service around the product (installation, integration, upkeep)",
    UNSPECIFIED: "stage not given",
}


@dataclass(frozen=True)
class SellerCode:
    code: str
    title: str
    stage: str  # one of STAGES or UNSPECIFIED
    inferred: bool  # True when the stage came from the title, not from the mapper


def infer_stage(title: str) -> str | None:
    """Trade stage named by a classification title ("... Merchant Wholesalers", "Retailers",
    "Retail trade of ..."), else None. Only the two trade stages are recognised: classification
    titles name them consistently, while manufacturing vs. service cannot be read from a title."""
    text = title.lower()
    if "wholesale" in text:
        return "distributor"
    if "retail" in text:
        return "retailer"
    return None


def describe(code: str, title: str, tagged: str | None) -> SellerCode:
    """The stage of one seller code: the mapper's tag, else the title, else unspecified."""
    if tagged in STAGE_RANK:
        return SellerCode(code, title, str(tagged), inferred=False)
    inferred = infer_stage(title)
    if inferred:
        return SellerCode(code, title, inferred, inferred=True)
    return SellerCode(code, title, UNSPECIFIED, inferred=False)


def _rank(stage: str) -> int:
    return STAGE_RANK.get(stage, 0)  # unspecified ranks with the producer stage


def _as_text(codes: Sequence[SellerCode]) -> str:
    def one(c: SellerCode) -> str:
        origin = ", from its title" if c.inferred else ""
        return f"{c.code} {c.title} ({c.stage}{origin})"

    return "; ".join(one(c) for c in codes)


def one_stage(
    codes: Sequence[SellerCode],
) -> tuple[list[SellerCode], list[SellerCode], str | None]:
    """(kept, excluded, note). Keeps the codes of the earliest stage present; the note says
    which codes were left out and why (None when nothing is excluded)."""
    if not codes:
        return [], [], None
    best = min(_rank(c.stage) for c in codes)
    kept = [c for c in codes if _rank(c.stage) == best]
    excluded = [c for c in codes if _rank(c.stage) != best]
    if not excluded:
        return kept, [], None
    note = (
        f"seller codes {_as_text(excluded)} left out of the supplier revenue: they sit at a "
        f"later stage of the same value chain than {_as_text(kept)}, so their revenue re-counts "
        "the goods and services the earlier stage already books (one stage per product, "
        "otherwise the same value is counted twice)"
    )
    return kept, excluded, note


def stage_of(stages: Mapping[str, str] | None, geography: str, code: str, title: str) -> SellerCode:
    """The stage of a mapped seller code from the stages kept on the estimate."""
    tagged = (stages or {}).get(f"{geography}:{code}")
    return describe(code, title, tagged)
