"""
Authentication routes (login, department join-code signup, logout, me, initial admin bootstrap)
and Admin user / department join-code management endpoints.
"""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.auth import (
    SESSION_COOKIE_NAME,
    check_rate_limit,
    clear_failed_attempts,
    clear_session_cookie,
    create_user_session,
    generate_join_code,
    get_current_user,
    hash_secret,
    is_valid_department,
    mask_join_code,
    record_failed_attempt,
    require_admin,
    revoke_all_user_sessions,
    revoke_session_token,
    serialize_user,
    set_session_cookie,
    verify_secret,
)
from backend.app.core.config import UCC_DEPARTMENTS
from backend.app.core.database import get_db
from backend.app.models.db_models import DepartmentJoinCode, User

router = APIRouter(prefix="/api")


class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=8, max_length=128)
    department: str


class BootstrapAdminRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=8, max_length=128)


class AdminUserCreateRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=8, max_length=128)
    role: Literal["member", "admin"] = "member"
    department: Optional[str] = None
    is_active: bool = True


class AdminUserUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    role: Optional[Literal["member", "admin"]] = None
    department: Optional[str] = None
    is_active: Optional[bool] = None
    new_password: Optional[str] = None


class JoinCodeUpdateRequest(BaseModel):
    join_code: Optional[str] = None
    generate: bool = False


class AdminCredentialResetRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_full_name: str = Field(min_length=2, max_length=120)
    new_email: str
    new_password: str = Field(min_length=8, max_length=128)
    confirm_phrase: str


def _normalize_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if "@" not in email or "." not in email.split("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    return email


def _client_key(request: Request, action: str, email: str) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{action}:{ip}:{email.lower()}"


@router.get("/auth/setup-status")
def get_setup_status(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    has_admin = db.query(User.id).filter(User.role == "admin").first() is not None
    return {
        "needs_admin_setup": not has_admin,
        "departments": list(UCC_DEPARTMENTS),
    }


@router.post("/auth/bootstrap-admin")
def bootstrap_admin(payload: BootstrapAdminRequest, response: Response, db: Session = Depends(get_db)):
    existing_admin = db.query(User.id).filter(User.role == "admin").first()
    if existing_admin:
        raise HTTPException(
            status_code=403,
            detail="Admin account already exists. Ask an administrator to create your account or sign in.",
        )
    email = _normalize_email(payload.email)
    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_secret(payload.password),
        role="admin",
        department=None,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    raw_token = create_user_session(db, user)
    set_session_cookie(response, raw_token)
    return {"user": serialize_user(user)}


@router.post("/auth/signup")
def signup_with_department(
    payload: SignupRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = _normalize_email(payload.email)
    bucket = _client_key(request, "signup", email)
    check_rate_limit(bucket)

    dept = payload.department.strip()
    if not is_valid_department(dept):
        raise HTTPException(status_code=400, detail="Invalid engineering department selected.")

    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    clear_failed_attempts(bucket)
    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_secret(payload.password),
        role="member",
        department=dept,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    raw_token = create_user_session(db, user)
    set_session_cookie(response, raw_token)
    return {"user": serialize_user(user)}


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = _normalize_email(payload.email)
    bucket = _client_key(request, "login", email)
    check_rate_limit(bucket)

    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_secret(payload.password, user.password_hash):
        record_failed_attempt(bucket)
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        record_failed_attempt(bucket)
        raise HTTPException(status_code=403, detail="Your account has been deactivated. Contact an administrator.")

    clear_failed_attempts(bucket)
    raw_token = create_user_session(db, user)
    set_session_cookie(response, raw_token)
    return {"user": serialize_user(user)}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    revoke_session_token(db, request.cookies.get(SESSION_COOKIE_NAME))
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/auth/me")
def get_me(user: User = Depends(get_current_user)):
    return {"user": serialize_user(user), "departments": list(UCC_DEPARTMENTS)}


# ============================================================================
# Admin User & Department Join Code Management
# ============================================================================

@router.get("/admin/users")
def admin_list_users(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(User).order_by(User.role.desc(), User.department.asc().nullsfirst(), User.id.asc()).all()
    return [serialize_user(u) for u in rows]


@router.post("/admin/users")
def admin_create_user(
    payload: AdminUserCreateRequest,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    email = _normalize_email(payload.email)
    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    dept: Optional[str] = None
    if payload.role == "member":
        dept = (payload.department or "").strip()
        if not is_valid_department(dept):
            raise HTTPException(status_code=400, detail="Department members must be assigned to one of the 7 departments.")

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_secret(payload.password),
        role=payload.role,
        department=dept,
        is_active=payload.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return serialize_user(user)


@router.patch("/admin/users/{user_id}")
def admin_update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")

    new_role = payload.role if payload.role is not None else target.role
    new_active = payload.is_active if payload.is_active is not None else target.is_active

    if target.role == "admin" and target.is_active and (new_role != "admin" or not new_active):
        active_admins = db.query(User.id).filter(User.role == "admin", User.is_active == True).count()  # noqa: E712
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Cannot deactivate or demote the last active administrator.")

    if payload.full_name is not None:
        cleaned = payload.full_name.strip()
        if len(cleaned) < 2:
            raise HTTPException(status_code=400, detail="Full name must be at least 2 characters.")
        target.full_name = cleaned

    revoke_needed = False
    if payload.role is not None and payload.role != target.role:
        target.role = payload.role
        revoke_needed = True

    if new_role == "admin":
        target.department = None
    elif payload.department is not None:
        dept = payload.department.strip()
        if not is_valid_department(dept):
            raise HTTPException(status_code=400, detail="Invalid engineering department.")
        if dept != target.department:
            target.department = dept
            revoke_needed = True
    elif not target.department:
        raise HTTPException(status_code=400, detail="Department members must be assigned to one of the 7 departments.")

    if payload.is_active is not None and payload.is_active != target.is_active:
        target.is_active = payload.is_active
        if not payload.is_active:
            revoke_needed = True

    if payload.new_password is not None:
        if len(payload.new_password) < 8:
            raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
        target.password_hash = hash_secret(payload.new_password)
        if target.id != admin.id:
            revoke_needed = True

    db.commit()
    db.refresh(target)
    if revoke_needed and target.id != admin.id:
        revoke_all_user_sessions(db, target.id)
    return serialize_user(target)


@router.delete("/admin/users/{user_id}")
def admin_delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own active administrator account.")
    if target.role == "admin" and target.is_active:
        active_admins = db.query(User.id).filter(User.role == "admin", User.is_active == True).count()  # noqa: E712
        if active_admins <= 1:
            raise HTTPException(status_code=400, detail="Cannot delete the last active administrator.")
    db.delete(target)
    db.commit()
    return {"deleted": user_id}


@router.post("/admin/users/{user_id}/revoke-sessions")
def admin_revoke_user_sessions(
    user_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    count = revoke_all_user_sessions(db, target.id)
    return {"user_id": user_id, "revoked_sessions": count}


@router.get("/admin/join-codes")
def admin_list_join_codes(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = {r.department: r for r in db.query(DepartmentJoinCode).all()}
    result = []
    for dept in UCC_DEPARTMENTS:
        rec = rows.get(dept)
        result.append(
            {
                "department": dept,
                "is_configured": rec is not None,
                "code_preview": rec.code_preview if rec else "",
                "updated_by": rec.updated_by if rec else "",
                "updated_at": rec.updated_at.isoformat() if rec and rec.updated_at else None,
            }
        )
    return result


@router.put("/admin/join-codes/{department}")
def admin_set_join_code(
    department: str,
    payload: JoinCodeUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    dept = department.strip()
    if not is_valid_department(dept):
        raise HTTPException(status_code=400, detail="Invalid engineering department.")

    if payload.generate:
        plain_code = generate_join_code(dept)
    else:
        plain_code = (payload.join_code or "").strip()
        if len(plain_code) < 6:
            raise HTTPException(status_code=400, detail="Join code must be at least 6 characters (or click Generate).")

    rec = db.query(DepartmentJoinCode).filter(DepartmentJoinCode.department == dept).first()
    if rec:
        rec.code_hash = hash_secret(plain_code)
        rec.code_preview = mask_join_code(plain_code)
        rec.updated_by = admin.full_name
    else:
        rec = DepartmentJoinCode(
            department=dept,
            code_hash=hash_secret(plain_code),
            code_preview=mask_join_code(plain_code),
            updated_by=admin.full_name,
        )
        db.add(rec)
    db.commit()
    db.refresh(rec)
    return {
        "department": dept,
        "plain_code": plain_code,
        "code_preview": rec.code_preview,
        "is_configured": True,
        "updated_by": rec.updated_by,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


@router.post("/admin/reset-credentials")
def admin_reset_own_credentials(
    payload: AdminCredentialResetRequest,
    response: Response,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.confirm_phrase.strip() != "RESET ADMIN":
        raise HTTPException(status_code=400, detail="Confirmation phrase must match 'RESET ADMIN' exactly.")
    if not verify_secret(payload.current_password, admin.password_hash):
        raise HTTPException(status_code=403, detail="Current admin password is incorrect.")

    new_email = _normalize_email(payload.new_email)
    conflict = db.query(User.id).filter(User.email == new_email, User.id != admin.id).first()
    if conflict:
        raise HTTPException(status_code=409, detail="That email address is already used by another account.")

    admin.full_name = payload.new_full_name.strip()
    admin.email = new_email
    admin.password_hash = hash_secret(payload.new_password)
    db.commit()

    revoke_all_user_sessions(db, admin.id)
    clear_session_cookie(response)
    return {"ok": True, "email": admin.email, "full_name": admin.full_name}
