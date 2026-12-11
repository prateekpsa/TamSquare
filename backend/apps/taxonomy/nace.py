"""NACE Rev. 2.1 codes in the classifications that statistical sources actually use.

Eurostat's structural business statistics are published by NACE Rev. 2 activity, the OECD and
ILOSTAT by ISIC Rev. 4. Rev. 2.1 renumbers and splits classes (2.1 47.63 is sporting equipment;
Rev. 2 47.63 is music and video recordings, sporting equipment is Rev. 2 47.64), so a Rev. 2.1
code must never be sent to those sources as if it were a Rev. 2 / ISIC code. `linked_codes`
returns every code of the target system the official tables link to the Rev. 2.1 code
(`nace_r2_1__nace_r2`: Eurostat correspondence table; `nace_r2_1__isic_r4`: that table chained
with UNSD's NACE Rev. 2 - ISIC Rev. 4), with the relation: one-to-many and many-to-one links
are `partial` (no shares are published), never reduced to one code.
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.taxonomy.models import CodeConcordance
from core.logging import get_logger

log = get_logger(__name__)

# systems this module translates from, and the systems it translates into
SOURCE_SYSTEM = "nace_r2_1"
TARGET_SYSTEMS = frozenset({"nace_r2", "isic_r4"})
# A class split over very many target codes (e.g. intermediation services link to 37 Rev. 2
# classes) says nothing useful about any one of them: no query is made for it.
MAX_LINKED_CODES = 12


@dataclass(frozen=True)
class CodeLink:
    code: str  # code in the target system, in that system's notation
    exact: bool  # the official table links the two codes one-to-one


def linked_codes(system: str | None, code: str | None, target: str) -> list[CodeLink] | None:
    """Codes of `target` that correspond to `code` of `system`.

    None: the code needs no translation (it is already in `target`'s notation, or the system is
    not one this module translates). A list (possibly empty) is the full translation: empty
    when the concordance is not loaded, the code is a section, or it links to more than
    MAX_LINKED_CODES codes. Callers query only the listed codes."""
    if system != SOURCE_SYSTEM or target not in TARGET_SYSTEMS or not code:
        return None
    rows = list(
        CodeConcordance.objects.filter(
            from_code__system__slug=SOURCE_SYSTEM,
            from_code__code=code.strip(),
            to_code__system__slug=target,
        )
        .select_related("to_code")
        .order_by("to_code__code")
    )
    if len(rows) > MAX_LINKED_CODES:
        log.info("nace_correspondence_too_diffuse", code=code, target=target, links=len(rows))
        return []
    return [CodeLink(r.to_code.code, r.relation == "exact") for r in rows]
