"""DuckDB-based local caching implementation."""
import duckdb
import pandas as pd
import os
from datetime import datetime, date
from typing import List, Optional, Any, Union

from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc

logger = get_logger(__name__)

DB_PATH = os.path.join(os.getcwd(), "prices.duckdb")

class PriceCache:
    """Manages local caching of price data using DuckDB."""
    
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(self.db_path)

    def _init_db(self):
        """Initialize database schema."""
        conn = self._get_conn()
        try:
            conn.execute("INSTALL 'json'; LOAD 'json';")  # If needed
            
            # Schema Migration: Check if 'date' in 'prices' is DATE (old) or TIMESTAMP (new)
            try:
                # Check existence
                conn.execute("SELECT 1 FROM prices LIMIT 0")
                # Check type
                cols = conn.execute("DESCRIBE prices").fetch_df()
                date_type = cols.loc[cols['column_name'] == 'date', 'column_type'].iloc[0]
                
                # If found and is DATE, drop it to upgrade
                if date_type == 'DATE':
                    logger.warning("Upgrading prices schema from DATE to TIMESTAMP. Dropping old cache.")
                    conn.execute("DROP TABLE prices")
            except Exception:
                # Table doesn't exist, proceed to create
                pass

            conn.execute("""
                CREATE TABLE IF NOT EXISTS prices (
                    provider VARCHAR,
                    ticker VARCHAR,
                    field VARCHAR,
                    date TIMESTAMP,
                    value DOUBLE,
                    asof_ts TIMESTAMP,
                    PRIMARY KEY (provider, ticker, field, date)
                );
                CREATE INDEX IF NOT EXISTS idx_prices_ticker_date ON prices (ticker, date);

                CREATE TABLE IF NOT EXISTS dataset_registry (
                    dataset_id UUID PRIMARY KEY,
                    dataset_type VARCHAR,
                    source_name VARCHAR,
                    filename VARCHAR,
                    uploaded_at_utc TIMESTAMP,
                    row_count INTEGER,
                    schema_json VARCHAR,
                    notes VARCHAR
                );
                CREATE INDEX IF NOT EXISTS idx_registry_type ON dataset_registry (dataset_type);

                CREATE TABLE IF NOT EXISTS ticker_map (
                    internal_ticker VARCHAR PRIMARY KEY,
                    bbg_ticker VARCHAR,
                    fs_ticker VARCHAR,
                    source VARCHAR,
                    created_at_utc TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS refdata (
                    provider VARCHAR,
                    ticker VARCHAR,
                    field VARCHAR,
                    value VARCHAR,
                    asof_date DATE,
                    fetched_at_utc TIMESTAMP,
                    PRIMARY KEY (provider, ticker, field, asof_date)
                );
                CREATE INDEX IF NOT EXISTS idx_refdata_lookup ON refdata (ticker, field, asof_date);

                CREATE TABLE IF NOT EXISTS universes (
                    as_of DATE,
                    index_code VARCHAR,
                    ticker VARCHAR,
                    provider VARCHAR,
                    fetched_at_utc TIMESTAMP,
                    PRIMARY KEY (index_code, ticker, as_of)
                );
                CREATE INDEX IF NOT EXISTS idx_univ_lookup ON universes (index_code, as_of);

                CREATE TABLE IF NOT EXISTS order_drafts (
                    draft_id VARCHAR PRIMARY KEY,
                    created_at_utc TIMESTAMP,
                    status VARCHAR,
                    payload_json VARCHAR,
                    mode VARCHAR,
                    symbol VARCHAR,
                    action VARCHAR,
                    quantity INTEGER,
                    order_type VARCHAR,
                    limit_price DOUBLE
                );
                
                CREATE TABLE IF NOT EXISTS ibkr_orders (
                    draft_id VARCHAR PRIMARY KEY,
                    order_id VARCHAR,
                    status VARCHAR,
                    submitted_at_utc TIMESTAMP,
                    raw_json VARCHAR
                );
                
                CREATE TABLE IF NOT EXISTS ibkr_order_status (
                    ts_utc TIMESTAMP,
                    order_id INTEGER,
                    perm_id INTEGER,
                    client_id INTEGER,
                    symbol VARCHAR,
                    action VARCHAR,
                    order_type VARCHAR,
                    lmt_price DOUBLE,
                    total_qty DOUBLE,
                    filled_qty DOUBLE,
                    remaining_qty DOUBLE,
                    avg_fill_price DOUBLE,
                    status VARCHAR,
                    last_error VARCHAR,
                    draft_id VARCHAR,
                    run_id VARCHAR,
                    PRIMARY KEY (order_id, ts_utc)
                );

                CREATE TABLE IF NOT EXISTS ibkr_fills (
                    ts_utc TIMESTAMP,
                    exec_id VARCHAR PRIMARY KEY,
                    order_id INTEGER,
                    perm_id INTEGER,
                    symbol VARCHAR,
                    side VARCHAR,
                    qty DOUBLE,
                    price DOUBLE,
                    commission DOUBLE,
                    currency VARCHAR,
                    exchange VARCHAR,
                    acct VARCHAR,
                    draft_id VARCHAR,
                    run_id VARCHAR
                );
                
                CREATE TABLE IF NOT EXISTS ibkr_positions_snapshots (
                    ts_utc TIMESTAMP,
                    acct VARCHAR,
                    symbol VARCHAR,
                    position DOUBLE,
                    avg_cost DOUBLE,
                    market_price DOUBLE,
                    market_value DOUBLE,
                    unrealized_pnl DOUBLE,
                    realized_pnl DOUBLE,
                    currency VARCHAR
                );
                
                CREATE TABLE IF NOT EXISTS ibkr_nav_snapshots (
                    ts_utc TIMESTAMP,
                    acct VARCHAR,
                    currency VARCHAR,
                    net_liquidation DOUBLE,
                    total_cash_value DOUBLE,
                    gross_position_value DOUBLE
                );
                
                CREATE TABLE IF NOT EXISTS ibkr_pnl_live (
                    ts_utc TIMESTAMP,
                    acct VARCHAR,
                    daily_pnl DOUBLE,
                    unrealized_pnl DOUBLE,
                    realized_pnl DOUBLE
                );
                
                CREATE TABLE IF NOT EXISTS decision_runs (
                    run_id VARCHAR PRIMARY KEY,
                    created_at_utc TIMESTAMP,
                    as_of DATE,
                    benchmark_index VARCHAR,
                    universe_size INTEGER,
                    notes VARCHAR
                );
                
                CREATE TABLE IF NOT EXISTS decision_scores (
                    run_id VARCHAR,
                    ticker VARCHAR,
                    name VARCHAR,
                    sector VARCHAR,
                    price DOUBLE,
                    value_score DOUBLE,
                    quality_score DOUBLE,
                    momentum_score DOUBLE,
                    lowvol_score DOUBLE,
                    composite_score DOUBLE,
                    score_details_json VARCHAR,
                    PRIMARY KEY (run_id, ticker)
                );
                
                CREATE TABLE IF NOT EXISTS decision_px (
                    run_id VARCHAR,
                    date DATE,
                    ticker VARCHAR,
                    px_last DOUBLE,
                    PRIMARY KEY (run_id, ticker, date)
                );

                CREATE TABLE IF NOT EXISTS alpha_evidence_pack (
                    run_id VARCHAR PRIMARY KEY,
                    created_at_utc TIMESTAMP,
                    payload_json VARCHAR
                );

                CREATE TABLE IF NOT EXISTS alpha_explanations (
                    run_id VARCHAR PRIMARY KEY,
                    created_at_utc TIMESTAMP,
                    model VARCHAR,
                    prompt_version VARCHAR,
                    explanation_md VARCHAR,
                    highlights_json VARCHAR,
                    data_coverage_json VARCHAR
                );

                CREATE TABLE IF NOT EXISTS alpha_runs (
                    run_id VARCHAR PRIMARY KEY,
                    created_at_utc TIMESTAMP,
                    as_of DATE,
                    benchmark_index VARCHAR,
                    method VARCHAR,
                    max_weight DOUBLE,
                    universe_size INTEGER,
                    provider VARCHAR,
                    params_json VARCHAR
                );

                CREATE TABLE IF NOT EXISTS alpha_holdings (
                    run_id VARCHAR,
                    ticker VARCHAR,
                    weight_pct DOUBLE,
                    composite_score DOUBLE,
                    PRIMARY KEY (run_id, ticker)
                );

                CREATE TABLE IF NOT EXISTS alpha_ai_decisions (
                    run_id VARCHAR,
                    created_at_utc TIMESTAMP,
                    model_name VARCHAR,
                    decision_json TEXT,
                    decision_md VARCHAR,
                    warnings_json TEXT,
                    PRIMARY KEY (run_id, model_name)
                );

                CREATE TABLE IF NOT EXISTS bb_eqs_cache (
                    screen_name VARCHAR,
                    screen_type VARCHAR,
                    group_name VARCHAR,
                    pit_date VARCHAR,
                    as_of VARCHAR,
                    data_parquet_path VARCHAR,
                    preview_json VARCHAR,
                    row_count INTEGER,
                    col_count INTEGER,
                    created_at_utc TIMESTAMP,
                    PRIMARY KEY (screen_name, screen_type, group_name, pit_date, as_of)
                );
            """)
            # --- Security Tables ---
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    username TEXT UNIQUE,
                    password_hash TEXT,
                    role TEXT, -- 'admin' or 'user'
                    is_active BOOLEAN DEFAULT TRUE,
                    created_at_utc TIMESTAMP,
                    last_login_utc TIMESTAMP
                );
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS auth_audit (
                    ts_utc TIMESTAMP,
                    event TEXT, -- login_success, login_fail, logout
                    username TEXT,
                    details_json TEXT
                );
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS action_audit (
                    ts_utc TIMESTAMP,
                    user_id TEXT,
                    username TEXT,
                    role TEXT,
                    action TEXT,
                    resource TEXT,
                    ok BOOLEAN,
                    details_json TEXT
                );
            """)

            # --- Update Order Drafts ---
            # Check if columns exist, if not add them
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN created_by_user_id TEXT")
            except: pass
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN created_by_username TEXT")
            except: pass
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN approved_by_user_id TEXT")
            except: pass
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN approved_at_utc TIMESTAMP")
            except: pass
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN status TEXT DEFAULT 'DRAFT'")
            except: pass
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN reject_reason TEXT")
            except: pass
            try:
                conn.execute("ALTER TABLE order_drafts ADD COLUMN account TEXT")
            except: pass
        finally:
            conn.close()

    def get_cached_history(
        self, 
        tickers: List[str], 
        field: str, 
        start: Union[date, datetime], 
        end: Union[date, datetime]
    ) -> pd.DataFrame:
        """
        Fetch cached data.
        Returns Wide DataFrame (index=Date, columns=Tickers).
        """
        conn = self._get_conn()
        try:
            # Convert dates to string/timestamp? DuckDB handles comparisons well.
            # Handle both date and datetime inputs
            # If purely date, we assume 00:00:00 for start, 23:59:59 for end?
            # Or just cast.
            
            # Start/End might be just dates if coming from old logic.
            # Cast to strings for safety if needed, or rely on drivers.
            
            s_ts = pd.Timestamp(start)
            e_ts = pd.Timestamp(end)
            if e_ts.time() == pd.Timestamp("00:00:00").time():
                e_ts = e_ts + pd.Timedelta(days=1, seconds=-1) # End of day

            query = """
                SELECT date, ticker, value 
                FROM prices 
                WHERE ticker IN (SELECT unnest(?)) 
                  AND field = ?
                  AND date BETWEEN ? AND ?
                ORDER BY date
            """
            
            df_long = conn.execute(query, [tickers, field, s_ts, e_ts]).fetch_df()
            
            if df_long.empty:
                return pd.DataFrame()
                
            # Pivot to Wide: index=date, columns=ticker, values=value
            df_wide = df_long.pivot(index="date", columns="ticker", values="value")
            df_wide.index = pd.to_datetime(df_wide.index)
            
            return df_wide
            
        except Exception as e:
            logger.error("Cache read failed", error=str(e))
            return pd.DataFrame()
        finally:
            conn.close()

    def upsert_history(self, df_wide: pd.DataFrame, provider: str, field: str):
        """
        Upsert historical data into cache.
        Expects Wide DataFrame (index=Date/Time, columns=Tickers).
        """
        if df_wide.empty:
            return

        conn = self._get_conn()
        try:
            # Convert Wide to Long for storage
            # Ensure index name is set
            if df_wide.index.name != "date":
                df_wide.index.name = "date"
                
            df_long = df_wide.reset_index().melt(
                id_vars=["date"], 
                var_name="ticker", 
                value_name="value"
            )
            df_long["provider"] = provider
            df_long["field"] = field
            df_long["asof_ts"] = now_utc()
            
            # Clean NaNs
            df_long = df_long.dropna(subset=["value"])
            
            if df_long.empty:
                return
                
            # Use temporary table for bulk insert
            conn.register("df_fresh", df_long)
            
            # Upsert Logic: remove conflicts then insert, or ON CONFLICT REPLACE
            # prices PK is (provider, ticker, field, date)
            conn.execute("""
                INSERT INTO prices (provider, ticker, field, date, value, asof_ts)
                SELECT provider, ticker, field, date, value, asof_ts FROM df_fresh
                ON CONFLICT (provider, ticker, field, date) 
                DO UPDATE SET value = EXCLUDED.value, asof_ts = EXCLUDED.asof_ts
            """)
            
            logger.info("Upserted to cache", count=len(df_long))
        except Exception as e:
            logger.error("Cache upsert failed", error=str(e))
        finally:
            conn.close()
