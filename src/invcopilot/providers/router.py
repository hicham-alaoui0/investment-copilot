"""Provider router and orchestration."""
from typing import Optional, List, Dict, Any, Tuple
import pandas as pd
from datetime import date

from invcopilot.config import settings
from invcopilot.providers.base import MarketDataProvider, ProviderResult, ProviderError
from invcopilot.providers.bloomberg import BloombergProvider
from invcopilot.providers.factset import FactSetUploadProvider
from invcopilot.providers.factset_api import FactSetApiProvider
from invcopilot.logging import get_logger

logger = get_logger(__name__)

class ProviderRouter(MarketDataProvider):
    """
    Orchestrates data fetching across multiple providers.
    Implements fallback logic: Bloomberg -> FactSet.
    """

    def __init__(self) -> None:
        self.bloomberg = BloombergProvider()
        
        # FACTSET_MODE: "upload", "api", "off"
        mode = settings.FACTSET_MODE.lower()
        self.factset: Optional[MarketDataProvider] = None
        
        if mode == "upload":
            self.factset = FactSetUploadProvider()
        elif mode == "api":
            self.factset = FactSetApiProvider()
        elif mode == "off":
            self.factset = None
        else:
            logger.warning("Unknown FACTSET_MODE, defaulting to upload", mode=mode)
            self.factset = FactSetUploadProvider()

    def ping(self) -> Tuple[bool, Optional[ProviderError]]:
        """
        Check overall health.
        Returns True if ANY provider is healthy.
        """
        bbg_ok, _ = self.bloomberg.ping()
        if bbg_ok:
            return True, None
        
        if self.factset:
            fs_ok, _ = self.factset.ping()
            if fs_ok:
                return True, None

        return False, ProviderError(
            provider="ROUTER",
            operation="ping",
            message="All providers unavailable",
            details="Check Bloomberg and FactSet configuration/SDKs"
        )

    def ping_all(self) -> Dict[str, bool]:
        """Check health of all providers."""
        bbg_ok, _ = self.bloomberg.ping()
        fs_ok = False
        if self.factset:
            fs_ok, _ = self.factset.ping()
            
        return {
            "BLOOMBERG": bbg_ok,
            "FACTSET": fs_ok
        }

    def get_universe(
        self, 
        index_code: str, 
        as_of: date, 
        min_price: Optional[float] = None, 
        min_adv_usd: Optional[float] = None
    ) -> ProviderResult[List[str]]:
        """
        Fetch universe with fallback.
        Priority: Bloomberg -> FactSet
        """
        # 1. Try Bloomberg
        res = self.bloomberg.get_universe(index_code, as_of, min_price, min_adv_usd)
        if res.ok:
            res.meta["provider"] = "BLOOMBERG"
            return res
        
        bbg_error = res.error
        
        # 2. Try FactSet
        fs_error = None
        if self.factset:
            res = self.factset.get_universe(index_code, as_of, min_price, min_adv_usd)
            if res.ok:
                res.meta["provider"] = "FACTSET"
                return res
            fs_error = res.error
        else:
             # Disabled case
             pass

        # 3. Both failed
        bbg_msg = bbg_error.message if bbg_error else 'Unknown'
        fs_msg = fs_error.message if fs_error else 'Disabled/Unknown'

        # Suggest Action
        action = ""
        if fs_error and ("table missing" in fs_msg.lower() or "no uploaded datasets" in fs_msg.lower()):
            action = " -> Action: Go to 'Data Uploads' page to ingest FactSet data."

        return ProviderResult(
            ok=False,
            error=ProviderError(
                provider="ROUTER",
                operation="get_universe",
                message="All providers failed",
                details=f"BBG: {bbg_msg} ({bbg_error.details if bbg_error else ''}) | FS: {fs_msg}{action}"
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
        """
        Fetch prices with fallback.
        Priority: Bloomberg -> FactSet
        """
        # 1. Try Bloomberg
        res = self.bloomberg.get_history_px(tickers, field, start, end, interval=interval)
        if res.ok:
            res.meta["provider"] = "BLOOMBERG"
            return res
        
        bbg_error = res.error

        # 2. Try FactSet
        fs_error = None
        if self.factset:
            res = self.factset.get_history_px(tickers, field, start, end, interval=interval)
            if res.ok:
                res.meta["provider"] = "FACTSET"
                return res
            fs_error = res.error

        # 3. Both failed
        bbg_msg = bbg_error.message if bbg_error else 'Unknown'
        fs_msg = fs_error.message if fs_error else 'Disabled/Unknown'
        
        # Suggest Action
        action = ""
        if fs_error and ("table missing" in fs_msg.lower() or "no uploaded datasets" in fs_msg.lower()):
            action = " -> Action: Go to 'Data Uploads' page to ingest FactSet data."
            
        return ProviderResult(
            ok=False,
            error=ProviderError(
                provider="ROUTER",
                operation="get_history_px",
                message="All providers failed",
                details=f"BBG: {bbg_msg} ({bbg_error.details if bbg_error else ''}) | FS: {fs_msg}{action}"
            )
        )

    def get_ref_data(self, tickers: List[str], fields: List[str]) -> ProviderResult[pd.DataFrame]:
        # Router implementation for ref data - try BBG only for now
        res = self.bloomberg.get_ref_data(tickers, fields)
        if res.ok:
            return res
            
        # Optional: Try FactSet API if mode=api and implemented?
        # For now, we stick to BBG primary.
        
        return ProviderResult(ok=False, error=res.error)

_router_instance = None

def get_provider() -> MarketDataProvider:
    """Get the singleton provider router."""
    global _router_instance
    if _router_instance is None:
        _router_instance = ProviderRouter()
    return _router_instance
