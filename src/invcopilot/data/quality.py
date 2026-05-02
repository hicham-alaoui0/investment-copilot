"""Data quality logic."""
import pandas as pd
from datetime import date
from typing import Dict, Any, List

def check_price_quality(df: pd.DataFrame, requested_end: date) -> Dict[str, Any]:
    """
    Perform quality checks on price DataFrame (Wide format).
    Checks: Duplicates, Gaps, Staleness, Extreme Jumps.
    """
    issues = {
        "duplicates": False,
        "gaps_detected": False,
        "stale_tickers": [],
        "extreme_jumps": []
    }
    
    if df.empty:
        return issues
        
    # 1. Duplicates
    if df.index.has_duplicates:
        issues["duplicates"] = True
    
    # 2. Gaps (global index check)
    # Check max gap in business days? 
    # Index is datetime
    if len(df) > 1:
        # Convert index to native python date to be safe or keep as timestamp
        # diff() returns Timedelta
        diffs = df.index.to_series().diff().dt.days
        max_gap = diffs.max()
        # > 5 days implies missing a full week roughly
        if max_gap > 5:
            issues["gaps_detected"] = True
            
    # 3. Staleness
    # Last valid index per column
    cutoff = pd.Timestamp(requested_end) - pd.Timedelta(days=3)
    
    # last_valid_index returns Timestamp/None
    last_valid = df.apply(pd.Series.last_valid_index)
    
    # Filter where last_valid < cutoff
    # Handle NaTs
    if not last_valid.empty:
        valid_stale = last_valid[last_valid < cutoff]
        if not valid_stale.empty:
            issues["stale_tickers"] = valid_stale.index.tolist()
    
    # 4. Extreme Jumps
    # abs(return) > 30%
    # Use pct_change
    try:
        returns = df.pct_change()
        # Find absolute values > 0.30
        jumps = returns[returns.abs() > 0.30].stack() # MultiIndex (Date, Ticker)
        
        for (d, t), val in jumps.items():
            issues["extreme_jumps"].append({
                "ticker": t,
                "date": d.strftime("%Y-%m-%d"),
                "return": float(val)
            })
    except Exception:
        pass # Handle case where pct_change might fail on non-numeric
        
    return issues
