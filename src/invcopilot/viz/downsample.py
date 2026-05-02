"""
Time-series downsampling algorithms.
Implements Largest-Triangle-Three-Buckets (LTTB) for preserving visual shape.
"""
import numpy as np
import pandas as pd
from typing import List, Tuple

def lttb_downsample(df: pd.DataFrame, x_col: str, y_col: str, threshold: int = 600) -> pd.DataFrame:
    """
    Downsample using a fast MinMax algorithm (Vectorized).
    Divides data into equal bins and picks the min and max Y points of each bin.
    Captures the visual envelope perfectly O(N) using NumPy.
    """
    if len(df) <= threshold:
        return df
    
    # Sort just in case
    if not df[x_col].is_monotonic_increasing:
        df = df.sort_values(x_col)

    data_y = df[y_col].values
    n = len(data_y)
    
    # We want roughly 'threshold' points.
    # We pick 2 points per bin (min and max).
    # So we need threshold / 2 bins.
    n_bins = int(threshold // 2)
    if n_bins < 1: n_bins = 1
    
    # Create bin indices
    # We split [0, 1, ..., n-1] into n_bins
    bins = np.array_split(np.arange(n), n_bins)
    
    selected_indices = []
    
    # Vectorized loop over bins is fast enough for <1000 bins
    for b in bins:
        if len(b) == 0: continue
        
        # Get Y values for this bin
        y_view = data_y[b]
        
        # Find indices of min and max in this local view
        argmin = np.argmin(y_view)
        argmax = np.argmax(y_view)
        
        # Convert to global indices
        idx_min = b[argmin]
        idx_max = b[argmax]
        
        selected_indices.append(idx_min)
        if idx_min != idx_max:
            selected_indices.append(idx_max)
            
    # Always include first and last to anchor
    selected_indices.append(0)
    selected_indices.append(n-1)
    
    # Unique and Sort
    selected_indices = np.unique(selected_indices)
    
    return df.iloc[selected_indices]

def simple_downsample(df: pd.DataFrame, threshold: int = 600) -> pd.DataFrame:
    """Fallback: Every k-th point."""
    if len(df) <= threshold: return df
    k = len(df) // threshold
    return df.iloc[::k]
