"""
auth.py - Password hashing, session tokens and the "who is calling?" dependency.

Design notes
------------
* Passwords are hashed with PBKDF2-HMAC-SHA256 + a random salt (standard
  library only, no extra dependency). Format: `iterations$salt$hash`.
* A login creates a random opaque token stored in the `auth_tokens` table.
  The frontend sends it as `Authorization: Bearer <token>`. Opaque tokens
  can be revoked instantly (logout) which stateless JWTs cannot.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import AuthToken, User, get_db, utcnow

_bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Return a salted PBKDF2 hash string for storing in the database."""
    salt = secrets.token_hex(16)
    iterations = settings.password_hash_iterations
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"{iterations}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Check a plain password against a stored hash (constant-time compare)."""
    try:
        iterations, salt, expected = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), expected)


def create_token(db: Session, user: User) -> str:
    """Create and store a new session token for the user."""
    token = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            token=token,
            user_id=user.id,
            expires_at=utcnow() + timedelta(hours=settings.token_ttl_hours),
        )
    )
    db.commit()
    return token


def revoke_token(db: Session, token: str) -> None:
    """Delete a token (used by logout)."""
    row = db.get(AuthToken, token)
    if row:
        db.delete(row)
        db.commit()


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency. Returns the logged-in user or raises 401."""
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in or session expired.")
    if creds is None:
        raise unauthorized
    row = db.get(AuthToken, creds.credentials)
    if row is None:
        raise unauthorized
    expires = row.expires_at
    # SQLite returns naive datetimes; treat them as UTC before comparing.
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=utcnow().tzinfo)
    if expires < utcnow():
        raise unauthorized
    user = db.get(User, row.user_id)
    if user is None:
        raise unauthorized
    return user
