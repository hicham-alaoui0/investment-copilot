"""Reference data logic with Read-Through Caching."""
import pandas as pd
import duckdb
from datetime import date
from typing import List, Optional, Any

from invcopilot.providers.router import ProviderRouter
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc

logger = get_logger(__name__)

def get_refdata_cached(
    router: ProviderRouter,
    tickers: List[str],
    fields: List[str],
    asof_date: date
) -> ProviderResult[pd.DataFrame]:
    """
    Fetch reference data, utilizing DuckDB cache.
    Strategy: Read-Through.
    1. Check cache for (ticker, field, asof_date).
    2. Identify missing items.
    3. Fetch missing from Router (Bloomberg).
    4. Upsert fresh data to Cache.
    5. Return merged result.
    """
    conn = duckdb.connect(DB_PATH)
    try:
        # 1. Check Cache
        # We need a long-form check: SELECT * FROM refdata WHERE ...
        # Construct large IN clause or temporary table
        
        req_df = pd.DataFrame([(t, f) for t in tickers for f in fields], columns=["ticker", "field"])
        conn.register("req_ref", req_df)
        
        query = """
            SELECT r.ticker, r.field, r.value
            FROM refdata r
            JOIN req_ref req ON r.ticker = req.ticker AND r.field = req.field
            WHERE r.asof_date = ?
        """
        cached_df = conn.execute(query, [asof_date]).fetch_df()
        
        # Determine missing
        # Create set of (ticker, field) keys
        found_keys = set(zip(cached_df["ticker"], cached_df["field"]))
        all_keys = set(zip(req_df["ticker"], req_df["field"]))
        missing_keys = all_keys - found_keys
        
        fresh_df = pd.DataFrame()
        
        if missing_keys:
            # Group by ticker for API call
            missing_tickers = list(set([k[0] for k in missing_keys]))
            # Fields might vary per ticker in generic case, but API usually takes matrix
            # We request ALL fields for ANY missing ticker to simplify, or just the specific missing fields?
            # Bloomberg API takes list of tickers and list of fields. 
            # If we split by field, we multiply requests.
            # Best effort: Fetch ALL requested fields for the missing tickers, even if some were cached.
            # Efficiency tradeoff: overwriting cache is fine.
            
            logger.info("RefData cache miss", missing_count=len(missing_keys))
            
            # Use Router
            res = router.get_ref_data(missing_tickers, fields)
            if not res.ok:
                # If fail, we can return Partial data from cache? 
                # Or fail hard? prompt: "If response parsing fails... return error"
                # But we might have some cached data.
                # Let's fail hard if we can't complete the request to ensure consistency.
                return ProviderResult(ok=False, error=res.error)
            
            fresh_wide = res.data
            # Convert to Long for storage
            # Fresh wide index is RangeIndex usually, depends on parse implementation.
            # Our bbg parser returns wide: rows=tickers, cols=fields? No, check bloomberg.py
            # _parse_ref_data_events returns list of dicts: [{'ticker': 'AAPL', 'PX_LAST': 100}, ...]
            
            fresh_data_list = []
            now_ts = now_utc()
            
            # Iterate fresh data DataFrame
            # It comes as Wide DataFrame (columns = Fields + ticker probably?)
            # bbg implementation: returns pd.DataFrame(data_rows), where data_rows has "ticker" key.
            
            if not fresh_wide.empty:
                if "ticker" not in fresh_wide.columns:
                     # fallback if it was set as index
                     fresh_wide = fresh_wide.reset_index() # assumes index might be ticker
                
                # Pivot Melt
                # id_vars = ticker, value_vars = fields present in columns
                available_fields = [f for f in fields if f in fresh_wide.columns]
                
                fresh_long = fresh_wide.melt(id_vars=["ticker"], value_vars=available_fields, var_name="field", value_name="value")
                
                # Add metadata
                fresh_long["provider"] = "BLOOMBERG" # Router currently primarily BBG for refdata
                fresh_long["asof_date"] = asof_date
                fresh_long["fetched_at_utc"] = now_ts
                
                # Upsert to Cache
                conn.register("fresh_ref", fresh_long)
                conn.execute("""
                    INSERT INTO refdata (provider, ticker, field, value, asof_date, fetched_at_utc)
                    SELECT provider, ticker, field, CAST(value AS VARCHAR), asof_date, fetched_at_utc 
                    FROM fresh_ref
                    ON CONFLICT (provider, ticker, field, asof_date) DO UPDATE 
                    SET value = EXCLUDED.value, fetched_at_utc = EXCLUDED.fetched_at_utc
                """)
                
                fresh_df = fresh_long[["ticker", "field", "value"]]

        # Merge Cached + Fresh
        # If we had simple df structure: ticker, field, value
        final_df = pd.concat([cached_df, fresh_df], ignore_index=True)
        
        # Pivot back to Wide for consumer (Index=ticker, Cols=fields)
        if final_df.empty:
             return ProviderResult(ok=True, data=pd.DataFrame())
             
        wide_result = final_df.pivot(index="ticker", columns="field", values="value")
        
        return ProviderResult(
            ok=True, 
            data=wide_result,
            meta={"source": "CACHE_HYBRID" if missing_keys else "CACHE_FULL"}
        )

    except Exception as e:
        logger.error("RefData fetch failed", error=str(e))
        return ProviderResult(
            ok=False, 
            error=ProviderError(provider="CACHE", operation="get_refdata", message=str(e))
        )
    finally:
        conn.close()
