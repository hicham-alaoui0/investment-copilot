"""
Authentication Logic.
Handles User CRUD and Login verification.
"""
import uuid
import duckdb
import os
from datetime import datetime
from typing import Optional

from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.security.passwords import hash_password, verify_password
from invcopilot.security.context import AuthContext
from invcopilot.security.audit import log_auth_event
from invcopilot.logging import get_logger

logger = get_logger(__name__)

def get_user_by_username(username: str) -> Optional[dict]:
    conn = duckdb.connect(DB_PATH)
    try:
        row = conn.execute(
            "SELECT user_id, username, password_hash, role, is_active FROM users WHERE username = ?",
            (username,)
        ).fetchone()
        if row:
            return {
                "user_id": row[0],
                "username": row[1],
                "password_hash": row[2],
                "role": row[3],
                "is_active": row[4]
            }
        return None
    finally:
        conn.close()

def create_user(username: str, password: str, role: str = "user") -> bool:
    """Creates a new user."""
    if get_user_by_username(username):
        return False
        
    p_hash = hash_password(password)
    user_id = str(uuid.uuid4())
    
    conn = duckdb.connect(DB_PATH)
    try:
        conn.execute(
            "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, username, p_hash, role, True, datetime.utcnow(), None)
        )
        log_auth_event("user_create", "system", {"target_user": username, "role": role})
        return True
    except Exception as e:
        logger.error(f"Create user failed: {e}")
        return False
    finally:
        conn.close()

def authenticate(username: str, password: str) -> Optional[AuthContext]:
    """
    Verifies credentials and returns AuthContext.
    """
    user = get_user_by_username(username)
    if not user:
        log_auth_event("login_fail", username, {"reason": "not_found"})
        return None
        
    if not user["is_active"]:
        log_auth_event("login_fail", username, {"reason": "disabled"})
        return None
        
    if verify_password(password, user["password_hash"]):
        # Success
        log_auth_event("login_success", username)
        
        # Update last login
        conn = duckdb.connect(DB_PATH)
        conn.execute("UPDATE users SET last_login_utc = ? WHERE user_id = ?", (datetime.utcnow(), user["user_id"]))
        conn.close()
        
        return AuthContext(
            user_id=user["user_id"],
            username=user["username"],
            role=user["role"],
            issued_at_utc=datetime.utcnow().isoformat()
        )
    else:
        log_auth_event("login_fail", username, {"reason": "bad_password"})
        return None

def bootstrap_admin_if_empty():
    """Checks if users table is empty; if so, loads from ENV."""
    conn = duckdb.connect(DB_PATH)
    try:
        count = conn.execute("SELECT count(*) FROM users").fetchone()[0]
        if count == 0:
            admin_user = os.getenv("ADMIN_BOOTSTRAP_USERNAME", "admin")
            admin_pass = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "admin123")
            logger.info("Bootstrapping first admin user...")
            create_user(admin_user, admin_pass, "admin")
    finally:
        conn.close()
