"""Cache Key Generation."""
import hashlib
from typing import List, Optional
from datetime import datetime

def make_chart_key(data_ref: str, window_days: int, tickers: List[str]) -> str:
    """Generate a stable string key for caching."""
    t_str = ",".join(sorted(tickers)) if tickers else "all"
    raw = f"{data_ref}|{window_days}|{t_str}"
    return hashlib.md5(raw.encode()).hexdigest()

def make_data_ref_key(data_ref: str) -> str:
    """Simple key for data ref."""
    return hashlib.md5(data_ref.encode()).hexdigest()
