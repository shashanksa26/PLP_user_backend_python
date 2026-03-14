"""
FastAPI dependencies for request-scoped operations.

The key dependency is `get_current_user` which validates the session token
sent by the frontend (via Authorization header) against the `user_sessions`
table and returns the authenticated user's ID and info.
"""

import hashlib
from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status, Request
import asyncpg

from app.database import get_pool


async def get_current_user(
    request: Request,
    authorization: str = Header(..., description="Bearer <session_token>"),
) -> dict:
    """
    Validate session token and return the authenticated user.

    The frontend sends the raw session token in the Authorization header.
    We SHA-256 hash it and look it up in `user_sessions`. If valid and not
    expired, we return the user record.

    Returns a dict with: user_id, email, full_name, is_active
    """
    # ── Extract token ──
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header format. Expected: Bearer <token>",
        )

    raw_token = authorization[7:].strip()
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token is missing.",
        )

    # ── Hash the token (matches how it is stored in user_sessions) ──
    token_hash = hashlib.md5(raw_token.encode()).hexdigest()

    pool: asyncpg.Pool = get_pool()

    # ── Look up session ──
    row = await pool.fetchrow(
        """
        SELECT
            s.session_id,
            s.user_id,
            s.expires_at,
            u.email,
            u.full_name,
            u.is_active,
            u.email_verified
        FROM user_sessions s
        JOIN users u ON u.user_id = s.user_id
        WHERE s.token_hash = $1
        """,
        token_hash,
    )

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token.",
        )

    # ── Check expiry ──
    if row["expires_at"] < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session token has expired.",
        )

    # ── Check account status ──
    if not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )

    return {
        "user_id": row["user_id"],
        "email": row["email"],
        "full_name": row["full_name"],
        "is_active": row["is_active"],
        "email_verified": row["email_verified"],
        "session_id": row["session_id"],
    }
