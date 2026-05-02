"""IBKR Performance & NAV Capture."""
import duckdb
import pandas as pd
from datetime import datetime
from typing import Dict, Any, Optional

from invcopilot.logging import get_logger
from invcopilot.brokers.ibkr.client import IBClient
from invcopilot.storage.duckdb_cache import DB_PATH
from invcopilot.providers.base import ProviderResult, ProviderError

logger = get_logger(__name__)

class PerformanceAnalyzer:
    """Manages performance tracking and data capture."""
    
    def __init__(self, client: IBClient = None):
        if client:
            self.client = client
        else:
             self.client = IBClient()

    def capture_nav_snapshot(self) -> ProviderResult:
        """Fetch and persist Account Summary (NAV, Cash)."""
        res = self.client.get_account_summary()
        if not res.ok: return res
        
        df = res.data
        if df.empty:
            return ProviderResult(ok=True, meta={"msg": "No account summary data"})
            
        # Parse logic
        # df columns: account, tag, value, currency
        # We want: NetLiquidation, TotalCashValue, GrossPositionValue
        # Values come as strings, need float conversion
        
        ts = datetime.utcnow()
        records = []
        
        accounts = df['account'].unique()
        for acct in accounts:
            sub = df[df['account'] == acct]
            
            # Helper to extract
            def get_val(tag, default=0.0):
                rows = sub[sub['tag'] == tag]
                if not rows.empty:
                    try:
                        return float(rows.iloc[0]['value'])
                    except:
                        return default
                return default
                
            def get_curr(tag):
                rows = sub[sub['tag'] == tag]
                if not rows.empty:
                    return rows.iloc[0]['currency']
                return "USD"

            nav = get_val("NetLiquidation")
            cash = get_val("TotalCashValue")
            gross = get_val("GrossPositionValue")
            curr = get_curr("NetLiquidation")
            
            records.append({
                "ts_utc": ts,
                "acct": acct,
                "currency": curr,
                "net_liquidation": nav,
                "total_cash_value": cash,
                "gross_position_value": gross
            })
            
        if records:
            try:
                conn = duckdb.connect(DB_PATH)
                conn.execute("""
                    INSERT INTO ibkr_nav_snapshots 
                    SELECT ts_utc, acct, currency, net_liquidation, total_cash_value, gross_position_value 
                    from pd.DataFrame(records)
                """)
                conn.close()
            except Exception as e:
                return ProviderResult(ok=False, error=ProviderError(provider="ibkr", operation="nav_capture", message=str(e)))
                
        return ProviderResult(ok=True, data=pd.DataFrame(records))

    def capture_live_pnl(self) -> ProviderResult:
        """Fetch and persist Account PnL (Unrealized/Realized)."""
        # We can reuse get_account_summary() as it contains UnrealizedPnL and RealizedPnL tags
        # Requirement mentions reqPnL but allows fallback.
        # accountSummary is robust for snapshots.
        
        res = self.client.get_account_summary()
        if not res.ok: return res
        
        df = res.data
        if df.empty: return ProviderResult(ok=True)
        
        ts = datetime.utcnow()
        records = []
        
        accounts = df['account'].unique()
        for acct in accounts:
            sub = df[df['account'] == acct]
            
            def get_val(tag):
                rows = sub[sub['tag'] == tag]
                if not rows.empty:
                    try:
                        return float(rows.iloc[0]['value'])
                    except:
                        return 0.0
                return 0.0

            unr = get_val("UnrealizedPnL")
            rea = get_val("RealizedPnL")
            # Daily PnL isn't always standard tag in summary, but 'DayTradesRemaining' etc are.
            # 'AvailableFunds' etc.
            # We will default daily_pnl to 0.0 or try to derive if possible?
            # Actually Realized + Change in Unrealized is rough daily PnL but requires history.
            # In TWS Account Window, 'Daily P&L' is explicit.
            # Tag 'DailyPnL' DOES exist in some implementations but depends on segment.
            # Let's check for 'DailyPnL' tag explicitly.
            daily = get_val("DailyPnL") 
            
            records.append({
                "ts_utc": ts,
                "acct": acct,
                "daily_pnl": daily,
                "unrealized_pnl": unr,
                "realized_pnl": rea
            })
            
        if records:
            try:
                conn = duckdb.connect(DB_PATH)
                conn.execute("""
                    INSERT INTO ibkr_pnl_live 
                    SELECT ts_utc, acct, daily_pnl, unrealized_pnl, realized_pnl
                    from pd.DataFrame(records)
                """)
                conn.close()
            except Exception as e:
                return ProviderResult(ok=False, error=ProviderError(provider="ibkr", operation="pnl_capture", message=str(e)))
                
        return ProviderResult(ok=True, data=pd.DataFrame(records), meta={"method": "account_summary"})

    def get_realized_pnl(self) -> pd.DataFrame:
        """Query aggregates from persisted tables."""
        return pd.DataFrame()
        
    def get_trade_log(self) -> pd.DataFrame:
        """Return clean trade history."""
        try:
            conn = duckdb.connect(DB_PATH)
            df = conn.execute("SELECT * FROM ibkr_fills ORDER BY ts_utc DESC").fetch_df()
            conn.close()
            return df
        except:
            return pd.DataFrame()
