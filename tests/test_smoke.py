import pytest
import pandas as pd
import duckdb
import os
from datetime import date, timedelta
from invcopilot.config import settings
from invcopilot.providers.base import ProviderResult

def test_config_loads():
    assert settings.APP_ENV in ["development", "production"]

def test_duckdb_cache_ops(tmp_path):
    """Test basic cache operations in a temp file."""
    db_file = tmp_path / "test.duckdb"
    from invcopilot.storage.duckdb_cache import PriceCache
    
    cache = PriceCache(str(db_file))
    
    # Create dummy data
    today = date.today()
    dates = pd.date_range(start=today - timedelta(days=5), periods=5)
    df = pd.DataFrame({
        "AAPL": [100.0, 101.0, 102.0, 103.0, 104.0],
        "MSFT": [200.0, 201.0, 202.0, 203.0, 204.0]
    }, index=dates)
    df.index.name = "date"
    
    # Test Upsert
    cache.upsert_history(df, "TEST", "PX_LAST")
    
    # Test Read
    read_df = cache.get_cached_history(
        ["AAPL", "MSFT"], 
        "PX_LAST", 
        today - timedelta(days=10), 
        today
    )
    
    assert not read_df.empty
    assert "AAPL" in read_df.columns
    assert len(read_df) == 5

def test_pipeline_structure():
    """Verify pipeline imports and signatures."""
    from invcopilot.data.prices import fetch_prices
    # We can't easily test full pipeline success without real provider or mocking router
    # But we can verify it fails gracefully with 'ROUTER' error as expected in this env
    
    res = fetch_prices(["AAPL"], start=date(2023,1,1), end=date(2023,1,5))
    assert not res.ok 
    # It should have tried router and failed
    assert res.error.provider == "ROUTER"
