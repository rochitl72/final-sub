import json
import hashlib
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .. import db, auth, guardrails

router = APIRouter(prefix="/api/submissions", tags=["submissions"])

SUBMISSION_TYPES = ("correction", "new_violation", "new_fine", "new_alias", "new_provision")


class SubmissionIn(BaseModel):
    review_item_id: Optional[int] = None
    submission_type: str
    state_code: Optional[str] = None
    district_code: Optional[str] = None
    payload: dict
    provenance_instrument: str
    provenance_date: str
    provenance_source_url: Optional[str] = None
    provenance_quote: Optional[str] = None


@router.post("")
def create_submission(body: SubmissionIn, user: auth.CurrentUser = Depends(auth.get_current_user)):
    if body.submission_type not in SUBMISSION_TYPES:
        raise HTTPException(400, f"submission_type must be one of {SUBMISSION_TYPES}")

    # Mandatory provenance -- this is the single most important guardrail in
    # the whole portal: Task A found zero provenance fields anywhere in the
    # original graph. Nothing is allowed in here without one.
    if not body.provenance_instrument or not body.provenance_date:
        raise HTTPException(
            422,
            "Every submission needs the gazette/notification number (provenance_instrument) and "
            "its date (provenance_date). This is non-negotiable: Task A's audit found the original "
            "dataset had zero provenance fields at all, which is why none of it could be verified.",
        )
    if body.state_code and user.role != "central_admin" and user.state_code and body.state_code != user.state_code:
        raise HTTPException(403, f"Your account is scoped to {user.state_code}; you cannot submit for {body.state_code}")

    flag = None
    if body.submission_type in ("new_fine", "correction") and "violation_code" in body.payload:
        check = guardrails.check_fine_ceiling(body.payload.get("violation_code"), body.payload.get("new_fine_first"))
        if not check["ok"]:
            if user.role == "contributor":
                raise HTTPException(422, {"message": "Statutory ceiling check failed", "detail": check["flag"]})
            flag = check["flag"]  # approver/central_admin can proceed with the flag recorded
        elif check["flag"]:
            flag = check["flag"]

    conn = db.get_portal_conn()
    cur = conn.execute(
        """INSERT INTO submissions
           (review_item_id, submission_type, state_code, district_code, payload_json,
            statutory_ceiling_flag, provenance_instrument, provenance_date, provenance_source_url,
            provenance_quote, submitted_by, submitted_at, status)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'pending') RETURNING id""",
        (body.review_item_id, body.submission_type, body.state_code, body.district_code,
         json.dumps(body.payload), flag, body.provenance_instrument, body.provenance_date,
         body.provenance_source_url, body.provenance_quote, user.id, db.now_iso()),
    )
    submission_id = cur.fetchone()["id"]
    if body.review_item_id:
        conn.execute("UPDATE review_items SET workflow_status = 'submitted' WHERE id = ?", (body.review_item_id,))
    db.log_action(conn, user.id, user.username, "submit", "submission", submission_id,
                  {"submission_type": body.submission_type, "state_code": body.state_code, "flagged": bool(flag)})
    conn.commit()
    conn.close()
    return {"id": submission_id, "status": "pending", "statutory_ceiling_flag": flag}


@router.get("")
def list_submissions(
    status: Optional[str] = Query(None),
    state_code: Optional[str] = Query(None),
    mine: bool = Query(False),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: auth.CurrentUser = Depends(auth.get_current_user),
):
    conn = db.get_portal_conn()
    count_clauses, count_params = [], []
    join_clauses, join_params = [], []
    jurisdiction = auth.jurisdiction_filter(user)
    if jurisdiction:
        count_clauses.append("state_code = ?"); count_params.append(jurisdiction)
        join_clauses.append("s.state_code = ?"); join_params.append(jurisdiction)
    if state_code:
        count_clauses.append("state_code = ?"); count_params.append(state_code)
        join_clauses.append("s.state_code = ?"); join_params.append(state_code)
    if status:
        count_clauses.append("status = ?"); count_params.append(status)
        join_clauses.append("s.status = ?"); join_params.append(status)
    if mine:
        count_clauses.append("submitted_by = ?"); count_params.append(user.id)
        join_clauses.append("s.submitted_by = ?"); join_params.append(user.id)

    count_where = f"WHERE {' AND '.join(count_clauses)}" if count_clauses else ""
    join_where = f"WHERE {' AND '.join(join_clauses)}" if join_clauses else ""
    total = conn.execute(f"SELECT COUNT(*) FROM submissions {count_where}", count_params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT s.*, u.full_name as submitted_by_name, u.designation as submitted_by_designation
            FROM submissions s JOIN users u ON u.id = s.submitted_by
            {join_where}
            ORDER BY s.submitted_at DESC LIMIT ? OFFSET ?""",
        join_params + [limit, offset],
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        d = dict(r)
        d["payload"] = json.loads(d.pop("payload_json"))
        out.append(d)
    return {"total": total, "items": out}


@router.get("/{submission_id}")
def get_submission(submission_id: int, user: auth.CurrentUser = Depends(auth.get_current_user)):
    conn = db.get_portal_conn()
    row = conn.execute(
        """SELECT s.*, u.full_name as submitted_by_name, u.designation as submitted_by_designation
           FROM submissions s JOIN users u ON u.id = s.submitted_by WHERE s.id = ?""",
        (submission_id,),
    ).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(404, "Submission not found")
    d = dict(row)
    d["payload"] = json.loads(d.pop("payload_json"))
    return d


class DecisionIn(BaseModel):
    note: Optional[str] = None
    override_ceiling: bool = False


def _patch_hash(d: dict) -> str:
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:16]


@router.post("/{submission_id}/approve")
def approve_submission(submission_id: int, body: DecisionIn,
                        user: auth.CurrentUser = Depends(auth.require_role("approver", "central_admin"))):
    conn = db.get_portal_conn()
    row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(404, "Submission not found")
    if row["status"] != "pending":
        conn.close()
        raise HTTPException(409, f"Submission is already {row['status']}")
    # Maker-checker: the person approving cannot be the person who submitted.
    if row["submitted_by"] == user.id:
        conn.close()
        raise HTTPException(403, "You cannot approve your own submission (maker-checker separation)")
    if row["statutory_ceiling_flag"] and not body.override_ceiling:
        conn.close()
        raise HTTPException(
            422,
            {"message": "This submission has a statutory-ceiling flag and needs an explicit override "
                        "with a justifying note to approve.", "flag": row["statutory_ceiling_flag"]},
        )
    if row["statutory_ceiling_flag"] and not body.note:
        conn.close()
        raise HTTPException(422, "An override of a statutory-ceiling flag requires a note explaining the exception")

    payload = json.loads(row["payload_json"])
    conn.execute(
        "UPDATE submissions SET status='approved', reviewed_by=?, reviewed_at=?, review_note=? WHERE id=?",
        (user.id, db.now_iso(), body.note, submission_id),
    )
    if row["review_item_id"]:
        conn.execute("UPDATE review_items SET workflow_status='approved' WHERE id=?", (row["review_item_id"],))

    patch = {
        "state_code": row["state_code"],
        "violation_code": payload.get("violation_code"),
        "vehicle_class": payload.get("vehicle_class"),
        "patch_type": row["submission_type"],
        "old_fine_first": payload.get("old_fine_first"),
        "old_fine_repeat": payload.get("old_fine_repeat"),
        "new_fine_first": payload.get("new_fine_first"),
        "new_fine_repeat": payload.get("new_fine_repeat"),
        "imprisonment_days": payload.get("imprisonment_days"),
        "effective_date": payload.get("effective_date") or row["provenance_date"],
        "rule_summary": payload.get("rule_summary") or row["provenance_quote"],
        "source_url": row["provenance_source_url"],
        "source_domain": (row["provenance_source_url"] or "").split("/")[2] if row["provenance_source_url"] and "://" in row["provenance_source_url"] else None,
    }
    patch["patch_hash"] = _patch_hash(patch)
    conn.execute(
        """INSERT INTO approved_patches
           (submission_id, state_code, violation_code, vehicle_class, patch_type, old_fine_first,
            old_fine_repeat, new_fine_first, new_fine_repeat, imprisonment_days, effective_date,
            rule_summary, source_url, source_domain, approved_by, approved_at, patch_hash)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (submission_id, patch["state_code"], patch["violation_code"], patch["vehicle_class"],
         patch["patch_type"], patch["old_fine_first"], patch["old_fine_repeat"], patch["new_fine_first"],
         patch["new_fine_repeat"], patch["imprisonment_days"], patch["effective_date"], patch["rule_summary"],
         patch["source_url"], patch["source_domain"], user.id, db.now_iso(), patch["patch_hash"]),
    )
    db.log_action(conn, user.id, user.username, "approve", "submission", submission_id,
                   {"override_ceiling": body.override_ceiling, "note": body.note})
    conn.commit()
    conn.close()
    return {"ok": True, "status": "approved", "patch_hash": patch["patch_hash"]}


@router.post("/{submission_id}/reject")
def reject_submission(submission_id: int, body: DecisionIn,
                       user: auth.CurrentUser = Depends(auth.require_role("approver", "central_admin"))):
    if not body.note:
        raise HTTPException(422, "A rejection needs a note explaining why")
    conn = db.get_portal_conn()
    row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(404, "Submission not found")
    if row["status"] != "pending":
        conn.close()
        raise HTTPException(409, f"Submission is already {row['status']}")
    if row["submitted_by"] == user.id:
        conn.close()
        raise HTTPException(403, "You cannot review your own submission (maker-checker separation)")
    conn.execute(
        "UPDATE submissions SET status='rejected', reviewed_by=?, reviewed_at=?, review_note=? WHERE id=?",
        (user.id, db.now_iso(), body.note, submission_id),
    )
    if row["review_item_id"]:
        conn.execute("UPDATE review_items SET workflow_status='rejected' WHERE id=?", (row["review_item_id"],))
    db.log_action(conn, user.id, user.username, "reject", "submission", submission_id, {"note": body.note})
    conn.commit()
    conn.close()
    return {"ok": True, "status": "rejected"}


@router.get("/check-ceiling/{violation_code}")
def check_ceiling(violation_code: str, new_fine_first: Optional[str] = Query(None),
                   user: auth.CurrentUser = Depends(auth.get_current_user)):
    """Lets the frontend validate a figure live, as the official types it,
    instead of only finding out after submitting."""
    return guardrails.check_fine_ceiling(violation_code, new_fine_first)
