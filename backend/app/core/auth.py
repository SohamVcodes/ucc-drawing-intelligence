"""
Authentication, password hashing (stdlib scrypt), HttpOnly DB sessions,
per-department join-code verification, and department RBAC helpers.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import threading
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.app.core.config import UCC_DEPARTMENTS, get_settings
from backend.app.core.database import get_db
from backend.app.models.db_models import Document, ExtractedCandidate, User, UserSession

SESSION_COOKIE_NAME = "ucc_session"

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32

_RATE_LOCK = threading.Lock()
_FAILED_ATTEMPTS: dict[str, list[float]] = defaultdict(list)
_MAX_ATTEMPTS = 10
_WINDOW_SECONDS = 300.0


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def hash_secret(plain: str) -> str:
    """Hash a password or join code using stdlib scrypt with random 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        plain.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_secret(plain: str, stored_hash: str) -> bool:
    """Verify a plaintext password or join code against a stored scrypt hash."""
    if not plain or not stored_hash:
        return False
    try:
        algo, n_s, r_s, p_s, salt_hex, dk_hex = stored_hash.split("$", 5)
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(
            plain.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(bytes.fromhex(dk_hex)),
        )
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


def mask_join_code(plain_code: str) -> str:
    cleaned = plain_code.strip()
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    return f"{cleaned[:2]}...{cleaned[-2:]}"


def generate_join_code(department: str) -> str:
    prefix = "".join(ch for ch in department.upper() if ch.isalnum())[:4] or "UCC"
    rand_part = secrets.token_hex(4).upper()
    return f"{prefix}-{rand_part[:4]}-{rand_part[4:]}"


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def check_rate_limit(bucket_key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        recent = [t for t in _FAILED_ATTEMPTS.get(bucket_key, []) if now - t < _WINDOW_SECONDS]
        _FAILED_ATTEMPTS[bucket_key] = recent
        if len(recent) >= _MAX_ATTEMPTS:
            raise HTTPException(
                status_code=429,
                detail="Too many failed attempts. Please wait a few minutes and try again.",
            )


def record_failed_attempt(bucket_key: str) -> None:
    now = time.monotonic()
    with _RATE_LOCK:
        recent = [t for t in _FAILED_ATTEMPTS.get(bucket_key, []) if now - t < _WINDOW_SECONDS]
        recent.append(now)
        _FAILED_ATTEMPTS[bucket_key] = recent


def clear_failed_attempts(bucket_key: str) -> None:
    with _RATE_LOCK:
        _FAILED_ATTEMPTS.pop(bucket_key, None)


def create_user_session(db: Session, user: User) -> str:
    cfg = get_settings(override_env=False)
    raw_token = secrets.token_urlsafe(32)
    expires = _utcnow() + timedelta(days=cfg.session_ttl_days)
    db.add(
        UserSession(
            token_hash=hash_session_token(raw_token),
            user_id=user.id,
            expires_at=expires,
            revoked=False,
        )
    )
    user.last_login_at = _utcnow()
    db.commit()
    return raw_token


def set_session_cookie(response: Response, raw_token: str) -> None:
    cfg = get_settings(override_env=False)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=cfg.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=cfg.cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


def revoke_session_token(db: Session, raw_token: Optional[str]) -> None:
    if not raw_token:
        return
    t_hash = hash_session_token(raw_token)
    sess = db.query(UserSession).filter(UserSession.token_hash == t_hash, UserSession.revoked == False).first()  # noqa: E712
    if sess:
        sess.revoked = True
        db.commit()


def revoke_all_user_sessions(db: Session, user_id: int) -> int:
    rows = db.query(UserSession).filter(UserSession.user_id == user_id, UserSession.revoked == False).all()  # noqa: E712
    for row in rows:
        row.revoked = True
    db.commit()
    return len(rows)


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "department": user.department if user.role != "admin" else None,
        "is_active": bool(user.is_active),
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


def is_valid_department(department: str) -> bool:
    return department in UCC_DEPARTMENTS


def is_admin(user: User) -> bool:
    return user.role == "admin"


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    t_hash = hash_session_token(raw_token)
    sess = db.query(UserSession).filter(UserSession.token_hash == t_hash).first()
    if not sess or sess.revoked:
        raise HTTPException(status_code=401, detail="Session expired or revoked. Please sign in again.")
    exp = _as_utc(sess.expires_at)
    if exp is None or exp < _utcnow():
        sess.revoked = True
        db.commit()
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    user = db.query(User).filter(User.id == sess.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Account disabled or not found.")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user


def effective_doc_department(doc: Document) -> str:
    if doc.confirmed_discipline and doc.confirmed_discipline != "Unknown":
        return doc.confirmed_discipline.strip()
    if doc.detected_discipline and doc.detected_discipline != "Unknown":
        return doc.detected_discipline.strip()
    if doc.project and doc.project.default_discipline and doc.project.default_discipline != "Unknown":
        return doc.project.default_discipline.strip()
    return "Unknown"


def effective_candidate_department(cand: ExtractedCandidate) -> str:
    if cand.engineering_discipline and cand.engineering_discipline != "Unknown":
        return cand.engineering_discipline.strip()
    if cand.document:
        return effective_doc_department(cand.document)
    return "Unknown"


def assert_department_access(user: User, resource_department: Optional[str]) -> None:
    if is_admin(user):
        return
    if not user.department or (resource_department or "").strip().lower() != user.department.strip().lower():
        raise HTTPException(
            status_code=403,
            detail=f"Access denied. Your account is scoped to '{user.department}'.",
        )


def resolve_scoped_department(user: User, requested_department: Optional[str]) -> Optional[str]:
    """
    For admins: honor requested_department (or None for all 7 departments).
    For department members: always return user.department; reject explicit cross-department requests.
    """
    req = (requested_department or "").strip() or None
    if is_admin(user):
        return req
    if not user.department:
        raise HTTPException(status_code=403, detail="Account has no assigned department.")
    if req and req.lower() != user.department.strip().lower():
        raise HTTPException(
            status_code=403,
            detail=f"Access denied. You can only access data for '{user.department}'.",
        )
    return user.department
