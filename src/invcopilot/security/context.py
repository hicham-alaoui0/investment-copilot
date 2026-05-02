"""
Auth Context & Token Management.
Provides request-scoped authentication context and secure token signing.
"""
import os
import json
import hmac
import hashlib
import base64
from datetime import datetime, timedelta
from typing import Optional
from dataclasses import dataclass, asdict
from contextvars import ContextVar

from invcopilot.logging import get_logger

logger = get_logger(__name__)

# Thread-local storage for current request context
# This allows tools to access the user without passing it through every function arg
_current_auth_context: ContextVar[Optional['AuthContext']] = ContextVar('auth_context', default=None)

@dataclass
class AuthContext:
    user_id: str
    username: str
    role: str
    issued_at_utc: str
    
    @classmethod
    def from_dict(cls, data: dict):
        return cls(**data)
        
    def to_dict(self):
        return asdict(self)

def get_secret_key() -> bytes:
    """Gets secret key from env. Raises in production if not set."""
    key = os.getenv("SECRET_KEY")
    if not key:
        env = os.getenv("APP_ENV", "development")
        if env == "production":
            raise RuntimeError("SECRET_KEY environment variable must be set in production")
        key = "dev-secret-key-change-me"
    return key.encode('utf-8')

def sign_token(ctx: AuthContext, valid_minutes: int = 120) -> str:
    """
    Creates a signed session token.
    Format: base64(json_ctx).base64(signature)
    """
    # Refresh timestamp to now
    ctx.issued_at_utc = datetime.utcnow().isoformat()
    data_str = json.dumps(ctx.to_dict())
    
    # Sign
    sig = hmac.new(get_secret_key(), data_str.encode('utf-8'), hashlib.sha256).digest()
    
    # Encode
    b64_data = base64.urlsafe_b64encode(data_str.encode('utf-8')).decode('utf-8')
    b64_sig = base64.urlsafe_b64encode(sig).decode('utf-8')
    
    return f"{b64_data}.{b64_sig}"

def verify_token(token: str) -> Optional[AuthContext]:
    """
    Verifies and parses a token. Returns None if invalid or expired.
    """
    try:
        if not token or "." not in token:
            return None
            
        b64_data, b64_sig = token.split(".")
        
        # Verify Signature
        expected_sig = hmac.new(get_secret_key(), base64.urlsafe_b64decode(b64_data), hashlib.sha256).digest()
        actual_sig = base64.urlsafe_b64decode(b64_sig)
        
        if not hmac.compare_digest(expected_sig, actual_sig):
            logger.warn("Invalid token signature")
            return None
            
        # Parse State
        data_json = base64.urlsafe_b64decode(b64_data).decode('utf-8')
        data = json.loads(data_json)
        ctx = AuthContext.from_dict(data)
        
        # Check Expiration (hardcoded 12 hours for now, session cookie style)
        issued = datetime.fromisoformat(ctx.issued_at_utc)
        if datetime.utcnow() - issued > timedelta(hours=12):
            logger.warn("Token expired")
            return None
            
        return ctx
        
    except Exception as e:
        logger.error(f"Token verification failed: {e}")
        return None

def set_execution_context(ctx: AuthContext):
    """Sets the thread-local context."""
    _current_auth_context.set(ctx)

def get_execution_context() -> Optional[AuthContext]:
    """Gets the current thread-local context."""
    return _current_auth_context.get()
