"""Read-only reference data from the audited graph -- what the entry/edit
forms populate their dropdowns from. Never written to from here."""
from fastapi import APIRouter, Depends, Query
from typing import Optional

from .. import db, auth

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/states")
def states(user: auth.CurrentUser = Depends(auth.get_current_user)):
    return [{"code": c, "name": n, "is_focus_state": c == db.FOCUS_STATE} for c, n in sorted(db.STATE_NAMES.items(), key=lambda x: x[1])]


@router.get("/violations")
def violations(q: Optional[str] = Query(None), limit: int = Query(200, le=500),
                user: auth.CurrentUser = Depends(auth.get_current_user)):
    conn = db.get_reference_conn()
    if q:
        rows = conn.execute(
            "SELECT code, name, grp, mv_section, section_status, severity FROM violation "
            "WHERE code LIKE ? OR name LIKE ? ORDER BY name LIMIT ?",
            (f"%{q}%", f"%{q}%", limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT code, name, grp, mv_section, section_status, severity FROM violation ORDER BY name LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/vehicle-classes")
def vehicle_classes(user: auth.CurrentUser = Depends(auth.get_current_user)):
    conn = db.get_reference_conn()
    rows = conn.execute("SELECT code, name, segment FROM vehicle_class ORDER BY segment, name").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@router.get("/penalty/{violation_code}")
def penalty_for_violation(violation_code: str, state_code: Optional[str] = Query(None),
                           user: auth.CurrentUser = Depends(auth.get_current_user)):
    """Shows what the audited graph currently says for this violation (and,
    if given, this state) -- the 'current value' an official is correcting
    or extending."""
    conn = db.get_reference_conn()
    if state_code:
        rows = conn.execute(
            "SELECT * FROM penalty WHERE violation_code = ? AND (state_code = ? OR scope='central') ORDER BY scope DESC",
            (violation_code, state_code),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM penalty WHERE violation_code = ? ORDER BY scope, state_code", (violation_code,)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
