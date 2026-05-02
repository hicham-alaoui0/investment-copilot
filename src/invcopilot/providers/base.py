"""Base provider interfaces."""
from abc import ABC, abstractmethod
from typing import Generic, TypeVar, Optional, List, Dict, Any
import pandas as pd
from datetime import date
from pydantic import BaseModel

from invcopilot.utils.errors import ProviderError

T = TypeVar("T")

class ProviderResult(BaseModel, Generic[T]):
    """Generic result type for provider operations."""
    model_config = {"arbitrary_types_allowed": True}
    
    ok: bool
    data: Optional[T] = None
    error: Optional[ProviderError] = None
    meta: Dict[str, Any] = {}

class MarketDataProvider(ABC):
    """Abstract base class for market data providers."""

    @abstractmethod
    def ping(self) -> tuple[bool, Optional[ProviderError]]:
        """
        Check connectivity to the provider.
        
        Returns:
            val (bool): True if healthy, False otherwise.
            error (ProviderError | None): Error details if unhealthy.
        """
        pass

    @abstractmethod
    def get_universe(
        self, 
        index_code: str, 
        as_of: date, 
        min_price: Optional[float] = None, 
        min_adv_usd: Optional[float] = None
    ) -> ProviderResult[List[str]]:
        """
        Fetch investment universe (list of tickers).
        
        Args:
            index_code: The index identifier (e.g. 'SPX Index' for BBG, 'SP50' for FactSet).
            as_of: The reference date.
            min_price: Minimum price filter.
            min_adv_usd: Minimum Average Daily Volume in USD filter.
            
        Returns:
            ProviderResult containing list of tickers strings.
        """
        pass

    @abstractmethod
    def get_history_px(
        self, 
        tickers: List[str], 
        field: str, 
        start: date, 
        end: date,
        interval: str = "1d"
    ) -> ProviderResult[pd.DataFrame]:
        """
        Fetch historical prices.
        
        Args:
            tickers: List of ticker strings.
                - BBG format: 'AAPL US Equity'
                - FactSet format: 'AAPL-US'
            field: The data field to fetch (e.g. 'PX_LAST', 'FG_PRICE').
            start: Start date.
            end: End date.
            interval: Bar interval ('1d', '1h', '5m', '1m'). Default '1d'.
            
        Returns:
            ProviderResult containing DataFrame with index=Date and columns=Tickers.
        """
        pass

    @abstractmethod
    def get_ref_data(
        self,
        tickers: List[str],
        fields: List[str]
    ) -> ProviderResult[pd.DataFrame]:
        """
        Fetch reference data (snapshot).
        
        Args:
            tickers: List of tickers.
            fields: List of fields (e.g. ['PX_LAST', 'NAME']).
            
        Returns:
            ProviderResult containing DataFrame.
        """
        pass
