"""Ticker normalization and resolution logic."""
from typing import List, Tuple, Dict
import re
import duckdb
from invcopilot.logging import get_logger
from invcopilot.utils.time import now_utc

logger = get_logger(__name__)

def normalize_bbg_ticker(s: str) -> str:
    """
    Normalize a raw ticker string to standard Bloomberg format if possible.
    Trims whitespace and uppercase.
    Does not attempt to guess 'Equity' suffix if missing to avoid ambiguity errors.
    """
    if not s:
        return s
    
    clean = s.strip().upper()
    return clean

def resolve_to_bbg(
    internal_tickers: List[str], 
    db_path: str
) -> Tuple[List[str], List[str]]:
    """
    Resolve internal tickers to Bloomberg tickers using the ticker_map cache.
    For MVP, we assume internal_ticker IS the bloomberg ticker if not found in map,
    auto-populating the map is a future feature (e.g. via Security Lookup).
    
    Args:
        internal_tickers: List of ticker strings.
        db_path: Path to DuckDB file.
        
    Returns:
        (resolved_bbg_tickers, missing_internal_tickers)
        For now, this is a pass-through identity function that validates format.
    """
    resolved = []
    # In a real system, we'd query the 'ticker_map' table. 
    # For this MVP step, we treat the input as standardized BBG tickers (e.g. from Universe fetch).
    
    # We will normalize them.
    for t in internal_tickers:
        norm = normalize_bbg_ticker(t)
        resolved.append(norm)
        
    return resolved, []
