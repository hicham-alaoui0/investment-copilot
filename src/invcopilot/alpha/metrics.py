"""Alpha Selector Metrics Fetching Layer."""
import uuid
import pandas as pd
import duckdb
from datetime import datetime
from typing import List, Optional

from invcopilot.logging import get_logger
from invcopilot.providers.base import ProviderResult, ProviderError
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.alpha.fields_config import METRIC_GROUPS

logger = get_logger(__name__)

def _cache_result(df: pd.DataFrame, metric_group: str, run_id: str):
    """Cache the result DataFrame to DuckDB."""
    if df.empty:
        return

    try:
        # Add metadata columns for the cache
        df_cache = df.copy()
        df_cache["run_id"] = run_id
        df_cache["metric_group"] = metric_group
        df_cache["cached_at"] = datetime.now()
        
        # Ensure column names are friendly (though usually they are uppercase from BBG)
        
        conn = duckdb.connect(DB_PATH)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alpha_refdata_cache (
                ticker VARCHAR,
                cached_at TIMESTAMP,
                run_id VARCHAR,
                metric_group VARCHAR,
                -- We use flexible schema or specific cols? 
                -- For MVP, lets assume we dump as is, relying on DuckDB's auto-schema for other cols might be tricky if schema changes.
                -- Better approach: JSON dump or specific columns if fixed.
                -- Given requirement "Store fetched panels", lets try to just append.
                -- BUT schema evolution is real.
                -- Let's stick to simple "Wide" storage with "create table as select ... limit 0" trick if not exists?
                -- Or better: Use 'INSERT OR IGNORE' logic or just generic table?
                -- Decision: We will store as JSON blob for the 'data' part to be robust, 
                -- OR simpler: for this MVP, we won't strictly enforce schema on the table creation here 
                -- but rely on Pandas to SQL.
            )
        """)
        # Actually, for Alpha factors, a rigorous schema is better, but fields change.
        # Let's use the 'experimental_relay' approach or just 'register' and 'insert'.
        # Since we have variable columns per group, we might need separate tables/single wide table with sparse cols?
        # Let's use a Key-Value (Long) format for the cache to be robust to field changes.
        
        # Melt to Long format
        # existing cols: ticker, field1, field2...
        # id_vars = [ticker]
        # value_vars = [fields]
        
        # Identify ticker col (usually first or named 'ticker'/'security')
        id_col = df_cache.columns[0] # Assumption: First column is ticker from get_ref_data
        
        # We need to make sure we know which one is ticker.
        # usually get_ref_data returns 'ticker' as index or column.
        
        # For now, let's keep it simple: Just write to DuckDB using the DataFrame directly. 
        # But we need a resilient way. 
        # OK, requirement says "alpha_refdata_cache".
        # Let's verify if we can just append.
        
        # Strategy: Use DuckDB's "CREATE TABLE IF NOT EXISTS AS SELECT ... WHERE 0=1" equivalent logic dynamically?
        # Too complex.
        # Better: Store in `alpha_refdata_cache` as (run_id, timestamp, group, ticker, field, value_str).
        
        # Melt
        df_long = df.melt(id_vars=[id_col], var_name="field", value_name="value")
        df_long["run_id"] = run_id
        df_long["metric_group"] = metric_group
        df_long["cached_at"] = datetime.now()
        # Rename id_col to 'ticker'
        df_long = df_long.rename(columns={id_col: "ticker"})
        
        # Ensure value is string to handle mixed types (floats, strings)
        df_long["value"] = df_long["value"].astype(str)
        
        # Reset table if schema mismatch is suspected (simple fix for dev)
        # In prod, use migration. Here, we just want it to work.
        # But dropping every time is bad for cache hit.
        # Better: Try INSERT, if fails, DROP and RECREATE.
        
        # Or just standard "CREATE TABLE IF NOT EXISTS" with the CORRECT schema.
        # If the file exists from previous run with 4 cols, we need to drop it.
        # We can't detect easily without querying schema.
        # Given this is a local cache for a prototype: DROP IF EXISTS is safest to clear bad state.
        
        conn.execute("DROP TABLE IF EXISTS alpha_refdata_cache")
        
        # Using v2 table to avoid schema conflicts with previous bad state
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alpha_refdata_cache_v2 (
                run_id VARCHAR,
                cached_at TIMESTAMP,
                metric_group VARCHAR,
                ticker VARCHAR,
                field VARCHAR,
                value VARCHAR
            )
        """)
        
        conn.register("df_insert", df_long)
        conn.execute("INSERT INTO alpha_refdata_cache_v2 SELECT run_id, cached_at, metric_group, ticker, field, value FROM df_insert")
        conn.close()
        
    except Exception as e:
        logger.error("Failed to cache alpha metrics", error=str(e))

def _validate_and_return(
    result: ProviderResult, 
    group: str, 
    required_fields: List[str]
) -> ProviderResult:
    """Validate presence of data and fields."""
    if not result.ok:
        return result

    df = result.data
    if df is None or df.empty:
         return ProviderResult(ok=False, error=ProviderError("ALPHA", group, "No data returned"))

    # Check columns
    missing = [f for f in required_fields if f not in df.columns]
    
    # Note: Provider might return partial columns if some failed. 
    # Strict requirement: "No partial success unless explicitly requested (default: fail hard)"
    if missing:
        return ProviderResult(
            ok=False, 
            error=ProviderError("ALPHA", group, f"Missing fields: {missing}")
        )
        
    # Check for empty/nulls in critical rows?
    # For now, if columns exist, we assume 'OK' but maybe warn on nulls.
    
    # Cache
    run_id = str(uuid.uuid4())
    _cache_result(df, group, run_id)
    
    # Attach run_id to meta
    meta = result.meta or {}
    meta["run_id"] = run_id
    
    return ProviderResult(ok=True, data=df, meta=meta)

def fetch_descriptors(router, cache, tickers: List[str], as_of: Optional[datetime] = None) -> ProviderResult:
    """Fetch Descriptive Data."""
    fields = METRIC_GROUPS["descriptors"]
    # Check cache? (Not requested in specific flow, usually we just hit provider for refresh)
    # The requirement implies fetching FROM provider.
    
    result = router.get_ref_data(tickers, fields)
    return _validate_and_return(result, "descriptors", fields)

def fetch_liquidity(router, cache, tickers: List[str], as_of: Optional[datetime] = None) -> ProviderResult:
    """Fetch Liquidity Metrics."""
    fields = METRIC_GROUPS["liquidity"]
    result = router.get_ref_data(tickers, fields)
    return _validate_and_return(result, "liquidity", fields)

def fetch_value_quality(router, cache, tickers: List[str], as_of: Optional[datetime] = None) -> ProviderResult:
    """Fetch Value and Quality Metrics (Combined)."""
    fields = METRIC_GROUPS["value"] + METRIC_GROUPS["quality"]
    result = router.get_ref_data(tickers, fields)
    return _validate_and_return(result, "value_quality", fields)

def persist_pipeline_run(
    run_id: str,
    top_df: pd.DataFrame,
    panel: pd.DataFrame,
    meta: dict
):
    """
    Persist the full context of a pipeline run to DuckDB for explanation.
    Stores JSON blobs for flexibility.
    """
    try:
        conn = duckdb.connect(DB_PATH)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alpha_pipeline_runs (
                run_id VARCHAR PRIMARY KEY,
                created_at TIMESTAMP,
                top_data_json JSON,   -- The final selection
                panel_data_json JSON, -- The raw scores/data used
                meta_json JSON        -- Run metadata
            )
        """)
        
        # Serialize
        # Use pandas to_json
        top_json = top_df.reset_index().to_json(orient="records", date_format="iso")
        
        # Panel can be large, maybe just keep Top N panel?
        # Requirement: "loads... raw metrics panel". If strict explanation, we need context.
        # But for "Why this stock selected", we really need the data FOR the selected stocks.
        # Storing full universe might be heavy. Let's store Top N + subset of others?
        # For MVP, let's store the full panel (filtered to top_df columns if possible, but panel is scores).
        # Actually panel has everything. Let's limit to top_df index to save space if needed.
        # But if we want to explain "Why NOT X", we need more.
        # Let's persist FULL panel for now, it's local.
        panel_json = panel.reset_index().to_json(orient="records", date_format="iso")
        
        # Ensure proper JSON string format
        import json
        meta_json = json.dumps(meta, default=str)
        
        # Insert
        # Insert into alpha_pipeline_runs (legacy/blob storage)
        conn.execute(
            "INSERT INTO alpha_pipeline_runs VALUES (?, ?, ?, ?, ?)",
            (run_id, datetime.now(), top_json, panel_json, meta_json)
        )

        # Insert into alpha_runs (structured metadata for reports)
        # Extract fields from meta/params
        # meta structure: {universe_size, provider, run_time, params: {index, as_of, method, weights...}}
        params = meta.get("params", {})
        
        as_of_val = params.get("as_of")
        # Ensure date object or string
        
        # Max weight might be in params or root
        max_w = params.get("max_weight") 
        if max_w is None: 
             # Try to infer or check if it was passed in differently
             pass

        conn.execute(
            """INSERT INTO alpha_runs (
                run_id, created_at_utc, as_of, benchmark_index, method, max_weight, universe_size, provider, params_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id, 
                datetime.utcnow(), 
                as_of_val, 
                params.get("index"), 
                params.get("method"), 
                max_w if max_w else 0.0,
                meta.get("universe_size"), 
                meta.get("provider"), 
                meta_json
            )
        )

        # Populate alpha_holdings for AI Decision Layer
        if not top_df.empty:
            # Check required columns
            # We need ticker (index or col), weight_pct, composite_score
            df_holdings = top_df.reset_index()
            # Normalize ticker col
            if "index" in df_holdings.columns and "ticker" not in df_holdings.columns:
                 df_holdings = df_holdings.rename(columns={"index": "ticker"})
            
            # Prepare minimal DF for insertion
            recs = []
            for _, r in df_holdings.iterrows():
                recs.append((
                    run_id,
                    r.get("ticker"),
                    r.get("WEIGHT_PCT", 0.0),
                    r.get("COMPOSITE_SCORE", 0.0)
                ))
            
            conn.executemany(
                "INSERT INTO alpha_holdings (run_id, ticker, weight_pct, composite_score) VALUES (?, ?, ?, ?)",
                recs
            )

        conn.close()
        logger.info("Persisted pipeline run", run_id=run_id, top_rows=len(top_df))
        
    except Exception as e:
        logger.error("Failed to persist pipeline run", run_id=run_id, error=str(e))
