"""
Password Hashing Utilities.
Uses Passlib with securely tuned defaults (Argon2 or BCrypt).
"""
from passlib.context import CryptContext
from invcopilot.logging import get_logger

logger = get_logger(__name__)

# Create a single context (configured to use argon2 or bcrypt)
pwd_context = CryptContext(
    schemes=["argon2", "bcrypt"],
    deprecated="auto",
)

def hash_password(password: str) -> str:
    """Hashes a plaintext password."""
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a password against a hash."""
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception as e:
        logger.error(f"Password verification error: {e}")
        return False
