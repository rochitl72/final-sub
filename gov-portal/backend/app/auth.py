"""
Named-official authentication for the gov-portal.

This is intentionally separate from the main app's backend/auth.py, which
is device-ID + 30-day-JWT for anonymous citizens on the public chatbot and
is unsuitable here: officials need named, invited, revocable accounts with
a jurisdiction and a role baked into the identity, because every action
they take is attributed in the audit log and every data change they submit
carries their name as its provenance.
"""
import os
import time
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import Optional

from . import db

SECRET_KEY = os.environ.get("GOV_PORTAL_JWT_SECRET", "dev-only-secret-change-in-production-via-env-var")
ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 8 * 3600  # 8-hour shift-length session, not 30 days like the citizen app

security = HTTPBearer(auto_error=False)

ROLES = ("contributor", "approver", "central_admin")


class CurrentUser(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    state_code: Optional[str] = None
    district_code: Optional[str] = None
    designation: Optional[str] = None


def create_token(user_row) -> str:
    payload = {
        "sub": str(user_row["id"]),
        "username": user_row["username"],
        "role": user_row["role"],
        "state_code": user_row["state_code"],
        "iat": int(time.time()),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def authenticate(username: str, password: str):
    conn = db.get_portal_conn()
    row = conn.execute("SELECT * FROM users WHERE username = ? AND active = 1", (username,)).fetchone()
    conn.close()
    if row is None or not db.verify_password(password, row["password_hash"]):
        return None
    return row


def get_current_user(creds: HTTPAuthorizationCredentials = Depends(security)) -> CurrentUser:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session")
    conn = db.get_portal_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ? AND active = 1", (payload["sub"],)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account no longer active")
    return CurrentUser(
        id=row["id"], username=row["username"], full_name=row["full_name"], role=row["role"],
        state_code=row["state_code"], district_code=row["district_code"], designation=row["designation"],
    )


def require_role(*allowed_roles: str):
    def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed_roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                 f"This action needs role {allowed_roles}, you have '{user.role}'")
        return user
    return _check


def jurisdiction_filter(user: CurrentUser) -> Optional[str]:
    """central_admin sees everything; everyone else is scoped to their own state."""
    return None if user.role == "central_admin" else user.state_code
