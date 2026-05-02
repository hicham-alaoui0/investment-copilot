"""Alpha Features Calculation (Momentum & Volatility)."""
import pandas as pd
import numpy as np
from typing import Optional
from invcopilot.providers.base import ProviderResult, ProviderError

def compute_returns_features(px_df: pd.DataFrame) -> ProviderResult:
    """
    Compute Momentum Features (1M, 3M, 6M, 12M Returns).
    Input px_df: Index=Date, Columns=Tickers.
    """
    if px_df.empty:
        return ProviderResult(ok=False, error=ProviderError("ALPHA_FEATURES", "returns", "Empty price history"))
    
    # Sort by date
    px_df = px_df.sort_index()
    
    # Periods (assuming trading days)
    periods = {
        "RETURN_1M": 21,
        "RETURN_3M": 63,
        "RETURN_6M": 126,
        "RETURN_12M": 252
    }
    
    features = {}
    
    for name, lag in periods.items():
        # Calculate pct_change
        # We want the latest available return for each ticker
        # (Latest Price / Price 'lag' days ago) - 1
        
        # Shifted
        try:
            # Current (last row)
            current = px_df.iloc[-1]
            
            # Px lag days ago (or approx)
            # Use shift on the whole DF to be safe with date alignment if we returned a series
            # But calculating just for the latest date is efficient:
            
            if len(px_df) <= lag:
                # Not enough history
                # We can't return hard error if SOME tickers have data, 
                # but if ALL lack data, maybe warning.
                # For now, fill with NaN
                ret = pd.Series(np.nan, index=px_df.columns)
            else:
                pct = px_df.pct_change(lag)
                ret = pct.iloc[-1] # Get latest
            
            features[name] = ret
            
        except Exception as e:
            # Log?
            features[name] = pd.Series(np.nan, index=px_df.columns)

    # Combine
    result_df = pd.DataFrame(features)
    # Result DF index is Ticker, columns are RETURN_1M, etc.
    
    return ProviderResult(ok=True, data=result_df)

def compute_volatility_features(px_df: pd.DataFrame) -> ProviderResult:
    """
    Compute Volatility Features (20D, 60D annualized).
    """
    if px_df.empty:
        return ProviderResult(ok=False, error=ProviderError("ALPHA_FEATURES", "volatility", "Empty price history"))

    px_df = px_df.sort_index()
    
    # Daily Returns
    daily_ret = px_df.pct_change()
    
    periods = {
        "VOL_20D": 20,
        "VOL_60D": 60
    }
    
    features = {}
    
    for name, window in periods.items():
        if len(daily_ret) < window:
             features[name] = pd.Series(np.nan, index=px_df.columns)
             continue
             
        # Rolling std dev (last value), annualized ( * sqrt(252) )
        vol = daily_ret.rolling(window=window).std().iloc[-1] * np.sqrt(252)
        features[name] = vol
        
    result_df = pd.DataFrame(features)
    return ProviderResult(ok=True, data=result_df)
