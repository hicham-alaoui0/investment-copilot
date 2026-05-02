"""Daily Brief Generator Logic."""
import pandas as pd
import numpy as np
from datetime import date, timedelta
from typing import Dict, Any, List, Optional, Union
from dataclasses import dataclass, field

from invcopilot.data.universe import fetch_universe
from invcopilot.data.prices import fetch_prices
from invcopilot.data.refdata import get_refdata_cached
from invcopilot.providers.router import get_provider
from invcopilot.logging import get_logger

logger = get_logger(__name__)

@dataclass
class DailyBriefResult:
    ok: bool
    summary_markdown: str = ""
    top_gainers_1d: Optional[pd.DataFrame] = None
    top_losers_1d: Optional[pd.DataFrame] = None
    top_movers_5d: Optional[pd.DataFrame] = None
    sector_summary: Optional[pd.DataFrame] = None
    meta: Dict[str, Any] = field(default_factory=dict)
    error: str = ""

def generate_daily_brief(
    index_code: str, 
    as_of: date, 
    top_n: int = 15
) -> DailyBriefResult:
    """
    Generate Daily Market Brief.
    """
    meta = {"warnings": [], "quality": {}}
    
    # 1. Fetch Universe
    logger.info("Fetching universe for brief", index=index_code, date=as_of)
    univ_res = fetch_universe(index_code, as_of)
    if not univ_res.ok or not univ_res.data:
        return DailyBriefResult(
            ok=False, 
            error=f"Universe fetch failed: {univ_res.error.message if univ_res.error else 'Unknown'}"
        )
    
    tickers = univ_res.data
    meta["universe_provider"] = univ_res.meta.get("provider", "Unknown")
    meta["universe_source"] = univ_res.meta.get("source", "Unknown")
    if "warning" in univ_res.meta:
        meta["warnings"].append(univ_res.meta["warning"])

    # 2. Fetch Prices (Lookback 14 days for safety to calculate 5D returns)
    start_date = as_of - timedelta(days=14)
    logger.info("Fetching prices for brief", start=start_date, end=as_of, count=len(tickers))
    
    px_res = fetch_prices(tickers, "PX_LAST", start=start_date, end=as_of)
    if not px_res.ok: 
        return DailyBriefResult(
            ok=False,
            error=f"Price fetch failed: {px_res.error.message if px_res.error else 'Unknown'}"
        )
        
    df_px = px_res.data
    meta["prices_source"] = px_res.meta.get("source", "Unknown")
    meta["quality"] = px_res.meta.get("quality", {})
    
    if df_px is None or df_px.empty:
         return DailyBriefResult(ok=False, error="No price data returned available for this range.")

    # 3. Fetch RefData
    fields = ["NAME", "GICS_SECTOR_NAME", "CUR_MKT_CAP", "CRNCY"]
    router = get_provider()
    
    logger.info("Fetching refdata for brief")
    ref_res = get_refdata_cached(router, tickers, fields, as_of)
    df_ref = ref_res.data if ref_res.ok else pd.DataFrame()
    
    # 4. Calculation
    df_px.index = pd.to_datetime(df_px.index)
    
    ts_as_of = pd.Timestamp(as_of)
    
    if ts_as_of not in df_px.index:
        latest_avail = df_px.index.max()
        if pd.isna(latest_avail):
             return DailyBriefResult(ok=False, error="No valid dates in price history.")
             
        meta["warnings"].append(f"Requested date {as_of} not found in prices. Using {latest_avail.date()}.")
        ts_as_of = latest_avail
        
    prices_t = df_px.loc[ts_as_of]
    
    # Returns
    returns_1d = df_px.pct_change(1).loc[ts_as_of]
    returns_5d = df_px.pct_change(5).loc[ts_as_of]
    
    # Metrics DataFrame
    metrics = pd.DataFrame({
        "Last_Px": prices_t,
        "Return_1D": returns_1d,
        "Return_5D": returns_5d
    })
    
    # Join RefData
    if not df_ref.empty:
        metrics = metrics.join(df_ref, how="left")
    else:
        metrics["NAME"] = metrics.index
        metrics["GICS_SECTOR_NAME"] = "Unknown"
        metrics["CUR_MKT_CAP"] = np.nan
        
    valid_1d = metrics.dropna(subset=["Return_1D"])
    
    # Top Lists
    top_gainers = valid_1d.nlargest(top_n, "Return_1D")
    top_losers = valid_1d.nsmallest(top_n, "Return_1D")
    
    valid_5d = metrics.dropna(subset=["Return_5D"])
    top_5d = valid_5d.nlargest(top_n, "Return_5D")
    
    # Sector Summary
    if "GICS_SECTOR_NAME" in metrics.columns:
        metrics["Up"] = metrics["Return_1D"] > 0
        metrics["Down"] = metrics["Return_1D"] < 0
        
        sector_grp = metrics.groupby("GICS_SECTOR_NAME").agg({
            "Return_1D": "mean",
            "Up": "sum",
            "Down": "sum",
            "Last_Px": "count"
        }).rename(columns={"Return_1D": "Avg_1D_Ret", "Last_Px": "Total_Count"})
        sector_grp = sector_grp.sort_values("Avg_1D_Ret", ascending=False)
    else:
        sector_grp = pd.DataFrame()

    # Summary Text
    mkt_move = "mixed"
    mean_ret = 0.0
    best_name = "N/A"
    best_ret_str = ""
    worst_name = "N/A"
    worst_ret_str = ""
    
    if not valid_1d.empty:
        mean_ret = valid_1d["Return_1D"].mean()
        if mean_ret > 0.005: mkt_move = "up"
        elif mean_ret < -0.005: mkt_move = "down"
        else: mkt_move = "flat"
        
        if not top_gainers.empty:
            r = top_gainers.iloc[0]
            best_name = str(r.get("NAME", r.name))
            best_ret_str = f"{r['Return_1D']:.2%}"
            
        if not top_losers.empty:
            r = top_losers.iloc[0]
            worst_name = str(r.get("NAME", r.name))
            worst_ret_str = f"{r['Return_1D']:.2%}"
        
    summary = f"""
### Daily Brief: {index_code} ({ts_as_of.date()})
**Market Sentiment**: The index is **{mkt_move}** (Avg Return: {mean_ret:.2%}).

**Coverage**:
- **Universe**: {len(tickers)} tickers
- **Prices Available**: {len(valid_1d)} tickers
- **Sectors Identified**: {len(sector_grp)}

**Highlights**:
- **Best Performer**: {best_name} ({best_ret_str})
- **Worst Performer**: {worst_name} ({worst_ret_str})
"""

    return DailyBriefResult(
        ok=True,
        summary_markdown=summary,
        top_gainers_1d=top_gainers,
        top_losers_1d=top_losers,
        top_movers_5d=top_5d,
        sector_summary=sector_grp,
        meta=meta
    )
