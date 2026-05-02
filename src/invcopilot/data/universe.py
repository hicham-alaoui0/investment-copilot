"""Universe data logic with caching."""
import duckdb
import pandas as pd
from datetime import date
from typing import List, Optional, Tuple

from invcopilot.providers.router import get_provider
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc

logger = get_logger(__name__)

def _get_conn():
    return duckdb.connect(DB_PATH)

def get_cached_universe(index_code: str, as_of: date) -> Tuple[Optional[List[str]], Optional[date]]:
    """
    Check cache for universe.
    Returns (tickers, actual_as_of) or (None, None).
    """
    conn = _get_conn()
    try:
        # Check table exists first
        try:
            conn.execute("SELECT 1 FROM universes LIMIT 0")
        except:
            return None, None

        # 1. Exact match
        query = "SELECT ticker FROM universes WHERE index_code = ? AND as_of = ?"
        df = conn.execute(query, [index_code, as_of]).fetch_df()
        
        if not df.empty:
            return df["ticker"].tolist(), as_of
            
        return None, None
    finally:
        conn.close()

def get_latest_cached_snapshot(index_code: str) -> Tuple[Optional[List[str]], Optional[date]]:
    """
    Find most recent snapshot for index.
    """
    conn = _get_conn()
    try:
        try:
            conn.execute("SELECT 1 FROM universes LIMIT 0")
        except:
            return None, None

        # Find max date
        q_date = "SELECT MAX(as_of) FROM universes WHERE index_code = ?"
        res = conn.execute(q_date, [index_code]).fetchone()
        if not res or res[0] is None:
            return None, None
            
        latest_date = res[0] # is a date object
        
        # Get tickers
        query = "SELECT ticker FROM universes WHERE index_code = ? AND as_of = ?"
        df = conn.execute(query, [index_code, latest_date]).fetch_df()
        
        return df["ticker"].tolist(), latest_date
    finally:
        conn.close()

def save_universe(index_code: str, as_of: date, tickers: List[str], provider: str):
    """Persist universe to cache."""
    if not tickers:
        return
        
    conn = _get_conn()
    try:
        df = pd.DataFrame({
            "as_of": [as_of] * len(tickers),
            "index_code": [index_code] * len(tickers),
            "ticker": tickers,
            "provider": [provider] * len(tickers),
            "fetched_at_utc": [now_utc()] * len(tickers)
        })
        
        conn.register("univ_save", df)
        # Upsert
        conn.execute("INSERT OR REPLACE INTO universes SELECT * FROM univ_save")
        logger.info("Saved universe to cache", index=index_code, date=as_of, count=len(tickers))
    except Exception as e:
        logger.error("Failed to save universe", error=str(e))
    finally:
        conn.close()

def fetch_universe(
    index_code: str,
    as_of: date,
    min_price: Optional[float] = None,
    min_adv_usd: Optional[float] = None
) -> ProviderResult[List[str]]:
    """
    Fetch universe with Read-Through Cache and Fallback.
    """
    # 1. Try Exact Cache
    cached, _ = get_cached_universe(index_code, as_of)
    if cached:
        return ProviderResult(
            ok=True,
            data=cached,
            meta={"source": "CACHE_EXACT", "as_of": as_of}
        )

    # 2. Fetch from Router
    router = get_provider()
    
    res = router.get_universe(index_code, as_of, min_price, min_adv_usd)
    
    if res.ok and res.data:
        # 3. Save to Cache
        prov = res.meta.get("provider", "UNKNOWN")
        save_universe(index_code, as_of, res.data, prov)
        return res
        
    # 4. Fallback to Latest Snapshot if Router Failed
    if not res.ok:
        latest, latest_date = get_latest_cached_snapshot(index_code)
        if latest:
            msg = f"Provider failed. Using latest snapshot from {latest_date}."
            return ProviderResult(
                ok=True,
                data=latest,
                meta={
                    "source": "CACHE_FALLBACK", 
                    "warning": msg,
                    "original_error": res.error.message if res.error else "Unknown"
                }
            )
            
    return res
