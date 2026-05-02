"""Portfolio Optimization Engine."""
import uuid
import pandas as pd
import numpy as np
import duckdb
from datetime import datetime
from typing import List, Optional, Dict, Literal

from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH

# Import cvxpy safely
_CVXPY_AVAILABLE = False
try:
    import cvxpy as cp
    _CVXPY_AVAILABLE = True
except ImportError:
    pass

logger = get_logger(__name__)

class PortfolioOptimizer:
    """Calculates optimal portfolio weights."""
    
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()
        
    def _init_db(self):
        try:
            conn = duckdb.connect(self.db_path)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS alpha_weights (
                    run_id VARCHAR,
                    timestamp TIMESTAMP,
                    strategy VARCHAR,
                    ticker VARCHAR,
                    weight DOUBLE
                )
            """)
            conn.close()
        except Exception as e:
            logger.error("Failed to init alpha_weights table", error=str(e))

    def _save_weights(self, weights: pd.Series, strategy: str) -> str:
        """Save weights to DuckDB and return run_id."""
        run_id = str(uuid.uuid4())
        ts = datetime.now()
        
        try:
            conn = duckdb.connect(self.db_path)
            # Create a DF for insertion
            df = weights.reset_index()
            df.columns = ["ticker", "weight"]
            df["run_id"] = run_id
            df["timestamp"] = ts
            df["strategy"] = strategy
            
            conn.register("weights_insert", df)
            conn.execute("INSERT INTO alpha_weights SELECT run_id, timestamp, strategy, ticker, weight FROM weights_insert")
            conn.close()
        except Exception as e:
            logger.error("Failed to save weights", error=str(e))
            
        return run_id

    def equal_weight(self, tickers: List[str], max_weight: float = 1.0) -> pd.Series:
        """1/N Allocation."""
        n = len(tickers)
        if n == 0:
            return pd.Series()
            
        w = 1.0 / n
        # Simple clamp (though if n is small, 1/n might exceed max_weight, 
        # implies we can't be fully invested. We'll verify constraints logic if strict.)
        # For simple EW, we usually ignore max_weight unless specified.
        # But if max_weight < 1/n, we cap and are under-invested.
        w = min(w, max_weight)
        
        weights = pd.Series(w, index=tickers)
        self._save_weights(weights, "equal_weight")
        return weights

    def risk_parity(self, px_df: pd.DataFrame, tickers: List[str], max_weight: float = 1.0) -> pd.Series:
        """
        Inverse Volatility Weighting (Simple Risk Parity).
        Weights ~ 1 / std_dev
        """
        if px_df.empty or len(tickers) == 0:
            return self.equal_weight(tickers, max_weight)
            
        # Filter vars
        valid_tickers = [t for t in tickers if t in px_df.columns]
        if not valid_tickers:
            return pd.Series()
            
        # Calculate Vol (using 60d or full history provided)
        # pct_change -> std
        rets = px_df[valid_tickers].pct_change().dropna()
        if rets.empty:
            logger.warning("No returns for risk parity calculation")
            return self.equal_weight(tickers, max_weight)
            
        vols = rets.std()
        
        # Invite Vol
        inv_vols = 1.0 / vols
        inv_vols = inv_vols.replace([np.inf, -np.inf], 0.0) # Safety
        
        # Normalize
        total_inv_vol = inv_vols.sum()
        if total_inv_vol == 0:
             return self.equal_weight(tickers, max_weight)
             
        raw_weights = inv_vols / total_inv_vol
        
        # Apply max cap heuristic?
        # If we cap, we need to redistribute. 
        # For MVP, simple clip and re-normalize ONCE.
        if raw_weights.max() > max_weight:
            raw_weights = raw_weights.clip(upper=max_weight)
            raw_weights = raw_weights / raw_weights.sum()
            
        weights = raw_weights
        self._save_weights(weights, "risk_parity")
        return weights

    def mean_variance(
        self, 
        px_df: pd.DataFrame, 
        expected_returns: pd.Series, 
        max_weight: float = 0.1, 
        l2_risk_aversion: float = 10.0
    ) -> pd.Series:
        """
        Markowitz Optimization using Cvxpy.
        Maximize: w.T * mu - (gamma/2) * w.T * Sigma * w
        Subject to: sum(w)=1, 0 <= w <= max_weight
        """
        tickers = expected_returns.index.tolist()
        
        if not _CVXPY_AVAILABLE:
            logger.warning("cvxpy not found, falling back to equal weight")
            return self.equal_weight(tickers, max_weight)
            
        # Align data
        valid_tickers = [t for t in tickers if t in px_df.columns]
        mu = expected_returns[valid_tickers]
        
        rets = px_df[valid_tickers].pct_change().dropna()
        if rets.empty:
            return self.equal_weight(tickers, max_weight)
            
        # Covariance Matrix
        sigma = rets.cov().values
        mu_vec = mu.values
        n = len(valid_tickers)
        
        # Optimization
        w = cp.Variable(n)
        gamma = cp.Parameter(nonneg=True, value=l2_risk_aversion)
        
        # Objective: Maximize returns - risk
        # Note: quad_form(x, P) is x.T * P * x
        risk = cp.quad_form(w, sigma)
        ret = mu_vec @ w
        obj = cp.Maximize(ret - (gamma / 2.0) * risk)
        
        constraints = [
            cp.sum(w) == 1,
            w >= 0,
            w <= max_weight
        ]
        
        prob = cp.Problem(obj, constraints)
        
        try:
            prob.solve()
            if w.value is None:
                raise ValueError("Solver failed")
                
            weights_series = pd.Series(w.value, index=valid_tickers)
            # Clean up small epsilons
            weights_series[weights_series < 1e-4] = 0.0
            weights_series = weights_series / weights_series.sum()
            
            self._save_weights(weights_series, "mean_variance")
            return weights_series
            
        except Exception as e:
            logger.error("Mean-Variance optimization failed", error=str(e))
            return self.equal_weight(tickers, max_weight)
