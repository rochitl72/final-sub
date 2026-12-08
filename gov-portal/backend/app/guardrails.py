"""
Server-side guardrails that make the exact class of bug Task A found
impossible to TYPE, not just possible to catch later in review.

Task A found the Section 177A cluster (13 violations) priced at Rs 1,500
when the statutory ceiling is Rs 500-1,000 -- a number nobody checked
against the provision it was supposedly derived from. This module looks up
that ceiling at submission time from the *audited* provision table and
blocks (or at minimum flags) any new fine figure that exceeds it, before
the row is ever created, so the same mistake cannot re-enter the dataset
through this portal.

This is deliberately a guardrail, not a hard law-engine: MV Act penalty
structure has enough real exceptions (repeat offence multipliers, state
multipliers on top of the central figure, special categories) that an
absolute block on every ceiling breach would itself produce false
rejections. So: a breach is always recorded as `statutory_ceiling_flag`
and is HARD-BLOCKED for a contributor, but an approver/central_admin may
override with a mandatory note explaining the exception (e.g. "state
multiplier applies per G.O. X").
"""
from typing import Optional
from . import db


def lookup_ceiling(violation_code: str) -> Optional[dict]:
    """Return the primary provision's statutory ceiling for a violation code,
    read from the read-only audited graph. None if no primary provision is
    linked (27 violations in the dataset have no MV Act section at all --
    Task A's finding -- and those simply get no automated ceiling check)."""
    conn = db.get_reference_conn()
    row = conn.execute(
        """SELECT p.act, p.section, p.title, p.max_fine, p.max_jail
           FROM violation_provision vp
           JOIN provision p ON p.id = vp.provision_id
           WHERE vp.violation_code = ? AND vp.kind = 'primary'
           LIMIT 1""",
        (violation_code,),
    ).fetchone()
    conn.close()
    if row is None:
        return None
    return dict(row)


def check_fine_ceiling(violation_code: str, new_fine_first) -> dict:
    """Returns {ok, ceiling, flag} -- flag is a human-readable string set
    only when the proposed figure exceeds the statutory ceiling, or when
    there is no ceiling on file to check against at all (the latter is
    informational, not blocking)."""
    if new_fine_first in (None, "", "null"):
        return {"ok": True, "ceiling": None, "flag": None}
    try:
        amount = float(str(new_fine_first).replace(",", "").replace("Rs", "").strip())
    except ValueError:
        return {"ok": False, "ceiling": None, "flag": "Fine amount is not a parseable number."}

    prov = lookup_ceiling(violation_code)
    if prov is None:
        return {
            "ok": True, "ceiling": None,
            "flag": f"No statutory provision is linked to {violation_code} in the audited dataset "
                    f"(27 violations have this gap per Task A) -- this figure cannot be checked "
                    f"against a ceiling automatically. An approver should verify the source document "
                    f"states this figure directly.",
        }
    ceiling = prov.get("max_fine")
    if ceiling is None:
        return {"ok": True, "ceiling": prov, "flag": None}
    if amount > ceiling:
        return {
            "ok": False, "ceiling": prov,
            "flag": f"Rs {amount:g} exceeds the statutory ceiling of Rs {ceiling:g} under "
                    f"{prov['act']} s.{prov['section']} ({prov['title']}). This is the exact "
                    f"shape of bug Task A found in the Section 177A cluster. A contributor cannot "
                    f"submit past this; an approver may override with a note citing the specific "
                    f"exception (e.g. a state multiplier notification) that justifies it.",
        }
    return {"ok": True, "ceiling": prov, "flag": None}
