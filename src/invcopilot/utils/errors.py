"""Custom error definitions."""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from invcopilot.utils.time import now_utc

class AppError(Exception):
    """Base application error."""
    pass

class ProviderError(BaseModel):
    """Structured error from a data provider."""
    provider: str
    operation: str
    message: str
    details: Optional[str] = None
    timestamp_utc: datetime = Field(default_factory=now_utc)

# Keep existing exceptions for other internal uses if needed, 
# but ProviderResult will use ProviderError model.
class ProviderException(AppError):
    """Base error for data providers (exception based)."""
    pass

class DataAuthError(ProviderException):
    """Authentication failed with provider."""
    pass

class DataNotFoundError(ProviderException):
    """Requested data not found."""
    pass

class ProviderConnectionError(ProviderException):
    """Network/Connection error with provider."""
    pass
