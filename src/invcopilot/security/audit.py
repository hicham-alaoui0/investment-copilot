"""
Audit Logging.
Logs security events (auth) and user actions (sensitive tools).
"""
import json
import duckdb
from datetime import datetime
from threading import Lock

from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.logging import get_logger
from invcopilot.security.context import AuthContext

logger = get_logger(__name__)

# Lock for writing to duckdb (simple concurrency safety)
_db_lock = Lock()

def log_auth_event(event: str, username: str, details: dict = None):
    """Logs login/logout events."""
    try:
        ts = datetime.utcnow()
        with _db_lock:
            conn = duckdb.connect(DB_PATH)
            conn.execute(
                "INSERT INTO auth_audit VALUES (?, ?, ?, ?)",
                (ts, event, username, json.dumps(details or {}))
            )
            conn.close()
        logger.info(f"Auth Event: {event} user={username}")
    except Exception as e:
        logger.error(f"Failed to log auth event: {e}")

def log_action(ctx: AuthContext, action: str, resource: str, ok: bool, details: dict = None):
    """Logs sensitive actions (tools, orders, etc)."""
    try:
        ts = datetime.utcnow()
        user_id = ctx.user_id if ctx else None
        username = ctx.username if ctx else "unknown"
        role = ctx.role if ctx else "unknown"
        
        with _db_lock:
            conn = duckdb.connect(DB_PATH)
            conn.execute(
                "INSERT INTO action_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ts, user_id, username, role, action, resource, ok, json.dumps(details or {}))
            )
            conn.close()
        logger.info(f"Action Log: user={username} action={action} res={resource} ok={ok}")
    except Exception as e:
        logger.error(f"Failed to log action: {e}")
