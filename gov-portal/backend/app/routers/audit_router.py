from fastapi import APIRouter, Depends, Query
from typing import Optional

from .. import db, auth

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("")
def list_audit_log(
    username: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    entity_type: Optional[str] = Query(None),
    limit: int = Query(100, le=500),
    offset: int = Query(0),
    user: auth.CurrentUser = Depends(auth.require_role("approver", "central_admin")),
):
    """Every action any official has taken, in order -- this IS the
    'proper logs of each one's action in progress' the brief asked for.
    Restricted to approver/central_admin: contributors see only their own
    activity (below), since the full log names everyone."""
    conn = db.get_portal_conn()
    clauses, params = [], []
    if username:
        clauses.append("username = ?"); params.append(username)
    if action:
        clauses.append("action = ?"); params.append(action)
    if entity_type:
        clauses.append("entity_type = ?"); params.append(entity_type)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total = conn.execute(f"SELECT COUNT(*) FROM audit_log {where}", params).fetchone()[0]
    rows = conn.execute(
        f"SELECT * FROM audit_log {where} ORDER BY at DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()
    conn.close()
    return {"total": total, "items": [dict(r) for r in rows]}


@router.get("/mine")
def my_audit_log(limit: int = Query(50, le=200), user: auth.CurrentUser = Depends(auth.get_current_user)):
    conn = db.get_portal_conn()
    rows = conn.execute(
        "SELECT * FROM audit_log WHERE user_id = ? ORDER BY at DESC LIMIT ?", (user.id, limit)
    ).fetchall()
    conn.close()
    return {"items": [dict(r) for r in rows]}
