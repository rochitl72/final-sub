import json
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional

from .. import db, auth

router = APIRouter(prefix="/api/review-items", tags=["review-items"])


@router.get("")
def list_review_items(
    state_code: Optional[str] = Query(None),
    workflow_status: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="audit_status"),
    kind: Optional[str] = Query(None),
    q: Optional[str] = Query(None, description="free-text search over subject/current_value"),
    limit: int = Query(50, le=200),
    offset: int = Query(0),
    user: auth.CurrentUser = Depends(auth.get_current_user),
):
    conn = db.get_portal_conn()
    clauses, params = [], []

    jurisdiction = auth.jurisdiction_filter(user)
    if jurisdiction:
        clauses.append("(state_code = ? OR state_code IS NULL)")
        params.append(jurisdiction)
    if state_code:
        clauses.append("state_code = ?")
        params.append(state_code)
    if workflow_status:
        clauses.append("workflow_status = ?")
        params.append(workflow_status)
    if status_filter:
        clauses.append("status = ?")
        params.append(status_filter)
    if kind:
        clauses.append("kind = ?")
        params.append(kind)
    if q:
        clauses.append("(subject LIKE ? OR current_value LIKE ? OR node_id LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total = conn.execute(f"SELECT COUNT(*) FROM review_items {where}", params).fetchone()[0]
    rows = conn.execute(
        f"""SELECT * FROM review_items {where}
            ORDER BY (priority IS NULL), priority ASC, impact_cells DESC
            LIMIT ? OFFSET ?""",
        params + [limit, offset],
    ).fetchall()
    conn.close()
    return {"total": total, "items": [dict(r) for r in rows]}


@router.get("/{item_id}")
def get_review_item(item_id: int, user: auth.CurrentUser = Depends(auth.get_current_user)):
    conn = db.get_portal_conn()
    row = conn.execute("SELECT * FROM review_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(404, "Review item not found")
    subs = conn.execute(
        """SELECT s.*, u.full_name as submitted_by_name, u.designation as submitted_by_designation
           FROM submissions s JOIN users u ON u.id = s.submitted_by
           WHERE s.review_item_id = ? ORDER BY s.submitted_at DESC""",
        (item_id,),
    ).fetchall()
    conn.close()
    out = dict(row)
    parsed_subs = []
    for s in subs:
        d = dict(s)
        d["payload"] = json.loads(d.pop("payload_json"))
        parsed_subs.append(d)
    out["submissions"] = parsed_subs
    return out


@router.post("/{item_id}/assign")
def assign_review_item(item_id: int, assignee_user_id: int,
                        user: auth.CurrentUser = Depends(auth.require_role("approver", "central_admin"))):
    conn = db.get_portal_conn()
    row = conn.execute("SELECT * FROM review_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(404, "Review item not found")
    conn.execute("UPDATE review_items SET assigned_to = ? WHERE id = ?", (assignee_user_id, item_id))
    db.log_action(conn, user.id, user.username, "assign", "review_item", item_id,
                   {"assignee_user_id": assignee_user_id})
    conn.commit()
    conn.close()
    return {"ok": True}
