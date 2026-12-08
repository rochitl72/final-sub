from fastapi import APIRouter, Depends
from .. import db, auth

router = APIRouter(prefix="/api/stats", tags=["stats"])


def _coverage_payload():
    """Shared by the authenticated heatmap and the public transparency page
    -- deliberately the exact same numbers, computed the exact same way, so
    the public page can never show something rosier than what officials see."""
    ref = db.get_reference_conn()
    portal = db.get_portal_conn()

    state_rows = ref.execute(
        """SELECT state_code, COUNT(*) as penalty_rows,
                  SUM(CASE WHEN verify_status='verified' THEN 1 ELSE 0 END) as verified_rows,
                  SUM(CASE WHEN verify_status='unverified' THEN 1 ELSE 0 END) as unverified_rows,
                  SUM(CASE WHEN verify_status='contradicted' THEN 1 ELSE 0 END) as contradicted_rows
           FROM penalty WHERE scope='state' GROUP BY state_code"""
    ).fetchall()

    approved_by_state = {
        r["state_code"]: r["n"]
        for r in portal.execute(
            "SELECT state_code, COUNT(*) as n FROM approved_patches GROUP BY state_code"
        ).fetchall()
        if r["state_code"]
    }
    pending_by_state = {
        r["state_code"]: r["n"]
        for r in portal.execute(
            "SELECT state_code, COUNT(*) as n FROM submissions WHERE status='pending' GROUP BY state_code"
        ).fetchall()
        if r["state_code"]
    }
    open_items_by_state = {
        r["state_code"]: r["n"]
        for r in portal.execute(
            "SELECT state_code, COUNT(*) as n FROM review_items WHERE workflow_status='open' AND state_code IS NOT NULL GROUP BY state_code"
        ).fetchall()
        if r["state_code"]
    }

    states = []
    for r in state_rows:
        code = r["state_code"]
        total = r["penalty_rows"] or 0
        verified = r["verified_rows"] or 0
        states.append({
            "state_code": code,
            "state_name": db.STATE_NAMES.get(code, code),
            "penalty_rows": total,
            "verified_rows": verified,
            "unverified_rows": r["unverified_rows"] or 0,
            "contradicted_rows": r["contradicted_rows"] or 0,
            "verified_pct": round(100 * verified / total, 1) if total else 0,
            "approved_patches": approved_by_state.get(code, 0),
            "pending_submissions": pending_by_state.get(code, 0),
            "open_review_items": open_items_by_state.get(code, 0),
            "is_focus_state": code == db.FOCUS_STATE,
        })
    states.sort(key=lambda s: -s["penalty_rows"])

    totals = {
        "total_states_tracked": len(states),
        "total_states_in_india": len(db.STATE_NAMES),
        "total_penalty_rows": sum(s["penalty_rows"] for s in states),
        "total_verified_rows": sum(s["verified_rows"] for s in states),
        "total_review_queue_items": portal.execute("SELECT COUNT(*) FROM review_items").fetchone()[0],
        "open_review_queue_items": portal.execute("SELECT COUNT(*) FROM review_items WHERE workflow_status='open'").fetchone()[0],
        "total_submissions": portal.execute("SELECT COUNT(*) FROM submissions").fetchone()[0],
        "approved_submissions": portal.execute("SELECT COUNT(*) FROM submissions WHERE status='approved'").fetchone()[0],
        "pending_submissions": portal.execute("SELECT COUNT(*) FROM submissions WHERE status='pending'").fetchone()[0],
        "rejected_submissions": portal.execute("SELECT COUNT(*) FROM submissions WHERE status='rejected'").fetchone()[0],
        "focus_state": db.FOCUS_STATE,
        "focus_state_name": db.STATE_NAMES.get(db.FOCUS_STATE),
    }

    section_status = dict(ref.execute(
        "SELECT section_status, COUNT(*) FROM violation GROUP BY section_status"
    ).fetchall())
    totals["violations_with_verified_section"] = section_status.get("verified", 0)
    totals["violations_total"] = sum(section_status.values())

    ref.close()
    portal.close()
    return {"states": states, "totals": totals}


@router.get("/coverage")
def coverage(user: auth.CurrentUser = Depends(auth.get_current_user)):
    return _coverage_payload()


def coverage_public():
    return _coverage_payload()
