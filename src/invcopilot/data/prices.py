"""Price data logic."""
import pandas as pd
from datetime import date, timedelta
from typing import List, Optional

from invcopilot.providers.router import get_provider
from invcopilot.storage.duckdb_cache import PriceCache
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc
from invcopilot.data.quality import check_price_quality

logger = get_logger(__name__)

# Singleton cache instance
_cache = PriceCache()

def fetch_prices(
    tickers: List[str],
    field: str = "PX_LAST",
    start: Optional[date] = None,
    end: Optional[date] = None,
    interval: str = "1d"
) -> ProviderResult[pd.DataFrame]:
    """
    Fetch prices using Read-Through Caching strategy.
    Include Data Quality Checks in metadata.
    """
    if interval is None: interval = "1d"
    if end is None:
        end = now_utc().date()
    if start is None:
        start = end - timedelta(days=30)
    
    logger.info("Fetching prices logic", count=len(tickers), start=str(start), end=str(end), interval=interval)

    result = None
    
    # 1. Check Cache (Only for Daily currently)
    cache_hit = False
    df_cached = pd.DataFrame()
    
    if interval == "1d":
        df_cached = _cache.get_cached_history(tickers, field, start, end)
        if not df_cached.empty:
            cached_tickers = set(df_cached.columns)
            requested_tickers = set(tickers)
            if requested_tickers.issubset(cached_tickers):
                cache_min = df_cached.index.min().date()
                cache_max = df_cached.index.max().date()
                if cache_min <= start and cache_max >= end:
                    cache_hit = True

    if cache_hit:
        logger.info("Cache Hit")
        result = ProviderResult(
            ok=True,
            data=df_cached[tickers],
            meta={"source": "CACHE", "provider": "DUCKDB", "interval": interval}
        )
    else:
        # 2. Fetch Fresh
        logger.info("Cache Miss - Fetching from Router")
        provider = get_provider()
        fetched_res = provider.get_history_px(tickers, field, start, end, interval=interval)
        
        if fetched_res.ok and fetched_res.data is not None and not fetched_res.data.empty:
            # 3. Upsert (Only upsert 1d for now to avoid polluting cache with mixed intervals without tagging)
            # Or if we trust timestamps?
            # Issue: 'prices' table doesn't have 'interval' column.
            # If we insert hourly bars, they go in.
            # Next time we query daily, we get hourly bars mixed in?
            # Yes, `get_cached_history` select * from prices within range.
            # So mixing them is BAD without schema change.
            # DECISION: ONLY CACHE DAILY DATA for now.
            if interval == "1d":
                source_provider = fetched_res.meta.get("provider", "UNKNOWN")
                _cache.upsert_history(fetched_res.data, source_provider, field)
            
            fetched_res.meta["source"] = "FRESH"
        
        result = fetched_res

    # 4. Quality Checks
    if result and result.ok and result.data is not None:
        issues = check_price_quality(result.data, end)
        result.meta["quality"] = issues
        
        # Log critical quality warnings if any
        if issues["stale_tickers"] or issues["extreme_jumps"]:
            logger.warning("Data quality issues detected", issues=issues)

    return result
