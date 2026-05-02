"""FactSet API provider implementation (Stub)."""
from datetime import date
from typing import Optional, List, Any
import pandas as pd

from invcopilot.providers.base import MarketDataProvider, ProviderResult, ProviderError
from invcopilot.config import settings, ProviderType
from invcopilot.logging import get_logger

logger = get_logger(__name__)

# Mock import for SDK presence check
try:
    import fds.sdk
    _SDK_AVAILABLE = True
except ImportError:
    _SDK_AVAILABLE = False

class FactSetApiProvider(MarketDataProvider):
    """
    FactSet Provider using official SDK (Placeholder).
    """

    def __init__(self) -> None:
        self.username = settings.FACTSET_USERNAME
        self.api_key = settings.FACTSET_API_KEY
        self.provider_name = ProviderType.FACTSET.value

    def ping(self) -> tuple[bool, Optional[ProviderError]]:
        """Check for SDK and Credentials."""
        # 1. SDK Check
        if not _SDK_AVAILABLE:
            return False, ProviderError(
                provider=self.provider_name,
                operation="ping",
                message="FactSet SDK missing",
                details="The 'fds.sdk' package is not installed."
            )

        # 2. Config Check
        if not self.username or not self.api_key:
            return False, ProviderError(
                provider=self.provider_name,
                operation="ping",
                message="FactSet config missing",
                details="USERNAME or API_KEY not set."
            )

        return True, None

    def get_universe(
        self, 
        index_code: str, 
        as_of: date, 
        min_price: Optional[float] = None, 
        min_adv_usd: Optional[float] = None
    ) -> ProviderResult[List[str]]:
        
        is_ok, error = self.ping()
        if not is_ok:
            return ProviderResult(ok=False, error=error)
            
        return ProviderResult(
            ok=False,
            error=ProviderError(
                provider=self.provider_name,
                operation="get_universe",
                message="Not Implemented",
                details="API implementation is currently a placeholder."
            )
        )

    def get_history_px(
        self, 
        tickers: List[str], 
        field: str, 
        start: date, 
        end: date,
        interval: str = "1d"
    ) -> ProviderResult[pd.DataFrame]:
        
        is_ok, error = self.ping()
        if not is_ok:
            return ProviderResult(ok=False, error=error)

        return ProviderResult(
            ok=False,
            error=ProviderError(
                provider=self.provider_name,
                operation="get_history_px",
                message="Not Implemented",
                details="API implementation is currently a placeholder."
            )
        )

    def get_ref_data(self, tickers: List[str], fields: List[str]) -> ProviderResult[pd.DataFrame]:
        return ProviderResult(
            ok=False,
            error=ProviderError(
                provider=self.provider_name,
                operation="get_ref_data",
                message="Not implemented",
                details="FactSet API Provider does not support reference data yet."
            )
        )
