"""Feature computation logic for Decision Scoring."""
import pandas as pd
import numpy as np
from typing import Dict, Any

def calculate_momentum(prices: pd.Series) -> Dict[str, float]:
    """
    Calculate momentum returns.
    Returns 3M, 6M, 12M raw returns.
    """
    if prices.empty or len(prices) < 20:
        return {"mom_3m": np.nan, "mom_6m": np.nan, "mom_12m": np.nan}
        
    def get_ret(lookback_days):
        if len(prices) <= lookback_days:
            return np.nan
        # Simple return: (Current / Lagged) - 1
        return (prices.iloc[-1] / prices.iloc[-1-lookback_days]) - 1

    # Approx trading days: 3M=63, 6M=126, 12M=252
    return {
        "mom_3m": get_ret(63),
        "mom_6m": get_ret(126),
        "mom_12m": get_ret(252)
    }

def calculate_volatility(prices: pd.Series) -> Dict[str, float]:
    """
    Calculate realized volatility (annualized).
    """
    if prices.empty or len(prices) < 20:
        return {"vol_20d": np.nan, "vol_60d": np.nan}
        
    returns = prices.pct_change().dropna()
    
    def get_vol(window):
        if len(returns) < window:
            return np.nan
        # Annualize assuming daily data (sqrt(252))
        return returns.tail(window).std() * np.sqrt(252)
        
    return {
        "vol_20d": get_vol(20),
        "vol_60d": get_vol(60)
    }

def calculate_drawdown(prices: pd.Series, window: int = 126) -> float:
    """Calculate Max Drawdown over window."""
    if prices.empty or len(prices) < window:
        return np.nan
        
    subset = prices.tail(window)
    roll_max = subset.cummax()
    dd = (subset - roll_max) / roll_max
    return dd.min()
