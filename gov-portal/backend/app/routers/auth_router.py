from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from .. import db, auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    user: auth.CurrentUser


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest):
    row = auth.authenticate(body.username, body.password)
    if row is None:
        raise HTTPException(401, "Incorrect username or password")
    token = auth.create_token(row)
    conn = db.get_portal_conn()
    conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (db.now_iso(), row["id"]))
    db.log_action(conn, row["id"], row["username"], "login")
    conn.commit()
    conn.close()
    user = auth.CurrentUser(
        id=row["id"], username=row["username"], full_name=row["full_name"], role=row["role"],
        state_code=row["state_code"], district_code=row["district_code"], designation=row["designation"],
    )
    return LoginResponse(token=token, user=user)


@router.get("/me", response_model=auth.CurrentUser)
def me(user: auth.CurrentUser = Depends(auth.get_current_user)):
    return user


class CreateUserRequest(BaseModel):
    username: str
    full_name: str
    email: str | None = None
    password: str
    role: str
    state_code: str | None = None
    district_code: str | None = None
    designation: str | None = None


@router.post("/users", response_model=auth.CurrentUser)
def create_user(body: CreateUserRequest, current: auth.CurrentUser = Depends(auth.require_role("central_admin"))):
    """Only central_admin can invite/create official accounts -- officials
    aren't self-service signups, per the brief's 'give it to relevant gov
    officials' framing (someone has to vouch for who gets an account)."""
    if body.role not in auth.ROLES:
        raise HTTPException(400, f"role must be one of {auth.ROLES}")
    conn = db.get_portal_conn()
    existing = conn.execute("SELECT 1 FROM users WHERE username = ?", (body.username,)).fetchone()
    if existing:
        conn.close()
        raise HTTPException(409, "Username already exists")
    cur = conn.execute(
        """INSERT INTO users (username, full_name, email, password_hash, role, state_code,
                               district_code, designation, active, created_at)
           VALUES (?,?,?,?,?,?,?,?,1,?) RETURNING id""",
        (body.username, body.full_name, body.email, db.hash_password(body.password), body.role,
         body.state_code, body.district_code, body.designation, db.now_iso()),
    )
    new_id = cur.fetchone()["id"]
    db.log_action(conn, current.id, current.username, "create_user", "user", new_id,
                   {"created_username": body.username, "role": body.role, "state_code": body.state_code})
    conn.commit()
    conn.close()
    return auth.CurrentUser(id=new_id, username=body.username, full_name=body.full_name, role=body.role,
                             state_code=body.state_code, district_code=body.district_code,
                             designation=body.designation)


@router.get("/users")
def list_users(current: auth.CurrentUser = Depends(auth.require_role("central_admin"))):
    conn = db.get_portal_conn()
    rows = conn.execute(
        "SELECT id, username, full_name, role, state_code, district_code, designation, active, created_at, last_login_at FROM users ORDER BY created_at"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
