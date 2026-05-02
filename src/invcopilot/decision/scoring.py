"""Decision Scoring Engine."""
import duckdb
import pandas as pd
import numpy as np
import uuid
from datetime import date, datetime, timedelta
from typing import List, Dict, Optional, Any

from invcopilot.logging import get_logger
from invcopilot.config import settings
from invcopilot.storage.duckdb_cache import DB_PATH, PriceCache
from invcopilot.providers.base import MarketDataProvider, ProviderResult
from invcopilot.decision import fields as F
from invcopilot.decision import features

logger = get_logger(__name__)

class ScoringEngine:
    """Computes and persists multi-factor utility scores for stocks."""
    
    def __init__(self, provider: MarketDataProvider, cache: PriceCache):
        self.provider = provider
        self.cache = cache
        
    def score_universe(
        self, 
        index_code: str, 
        as_of: date,
        weights: Optional[Dict[str, float]] = None
    ) -> ProviderResult[str]:
        """
        Score the entire universe of an index.
        Returns the run_id.
        """
        # 1. Get Universe
        # Try cache first? The provider.get_universe should handle caching if implemented, 
        # or we rely on provider. 
        # For now, let's call provider.
        res = self.provider.get_universe(index_code, as_of)
        if not res.ok:
            return ProviderResult(ok=False, error=res.error)
            
        tickers = res.data
        if not tickers:
            return ProviderResult(ok=False, meta={"msg": "Empty universe"})
            
        # 2. Score
        return self.score_tickers(tickers, as_of, index_code, weights)

    def score_tickers(
        self,
        tickers: List[str],
        as_of: date,
        benchmark_name: str = "Custom",
        weights: Optional[Dict[str, float]] = None
    ) -> ProviderResult[str]:
        """
        Main scoring logic.
        """
        run_id = str(uuid.uuid4())
        logger.info("Starting scoring run", run_id=run_id, count=len(tickers))
        
        # Default Weights
        # Factors: Value, Quality, Momentum, LowVol
        if not weights:
            weights = {
                "value": 0.25,
                "quality": 0.25,
                "momentum": 0.30,
                "lowvol": 0.20
            }
            
        # 1. Fetch Fundamental Data (Snapshot)
        req_fields = F.REQUIRED_FIELDS + F.VALUE_FIELDS + F.QUALITY_FIELDS
        # We might want to use cache if available for today?
        # get_ref_data generally hits provider.
        res_ref = self.provider.get_ref_data(tickers, req_fields)
        if not res_ref.ok:
             return ProviderResult(ok=False, error=res_ref.error)
        df_ref = res_ref.data
        
        # 2. Fetch History (Prices)
        # End date = as_of
        # Start date = as_of - 1.5 year (buffer for 252d + vol)
        start_date = as_of - timedelta(days=400)
        
        # Try cache first for history? 
        # The PriceCache.get_cached_history can be used, but we might have gaps.
        # For robustness, we assume provider.get_history_px handles cache/fetch.
        # But our provider interface isn't explicitly caching-aware yet in all implementations.
        # Let's rely on provider.
        res_hist = self.provider.get_history_px(tickers, F.PX_LAST, start_date, as_of)
        if not res_hist.ok:
             # If completely failed, we can't do mom/vol
             logger.warning("History fetch failed, skipping technicals", error=res_hist.error)
             df_hist = pd.DataFrame()
        else:
             df_hist = res_hist.data
             
        # 3. Compute Scores
        scores = []
        
        # Pre-calc market metrics if we want relative? 
        # We do z-score across the universe, so relative is implicit.
        
        for ticker in tickers:
            # Metadata
            row_ref = df_ref[df_ref['ticker'] == ticker]
            name = row_ref.iloc[0][F.NAME] if not row_ref.empty and F.NAME in row_ref.columns else ticker
            sector = row_ref.iloc[0][F.SECTOR] if not row_ref.empty and F.SECTOR in row_ref.columns else "Unknown"
            
            # Fundamentals
            # Helper to get float
            def get_f(fld):
                if row_ref.empty or fld not in row_ref.columns: return np.nan
                try:
                    return float(row_ref.iloc[0][fld])
                except:
                    return np.nan

            pe = get_f(F.PE_RATIO)
            pb = get_f(F.PB_RATIO)
            ev = get_f(F.EV_EBITDA)
            
            roe = get_f(F.ROE)
            pm = get_f(F.PROF_MARGIN)
            gm = get_f(F.GROSS_MARGIN)
            
            # Technicals
            if not df_hist.empty and ticker in df_hist.columns:
                series = df_hist[ticker].dropna()
                mom = features.calculate_momentum(series)
                vol = features.calculate_volatility(series)
                px_last = series.iloc[-1] if not series.empty else np.nan
            else:
                mom = {}
                vol = {}
                px_last = np.nan
                
            scores.append({
                "ticker": ticker,
                "name": name,
                "sector": sector,
                "price": px_last,
                # Raw Factors
                "pe": pe, "pb": pb, "ev": ev,
                "roe": roe, "pm": pm, "gm": gm,
                "mom_12m": mom.get("mom_12m", np.nan),
                "vol_60d": vol.get("vol_60d", np.nan)
            })
            
        df_scores = pd.DataFrame(scores)
        if df_scores.empty:
            return ProviderResult(ok=False, meta={"msg": "No data computed"})
            
        # 4. Normalize & Combine (Vectorized)
        def z_score(series, invert=False):
            # Winsorize 1/99
            lower = series.quantile(0.01)
            upper = series.quantile(0.99)
            clipped = series.clip(lower, upper)
            
            mean = clipped.mean()
            std = clipped.std()
            
            if std == 0 or np.isnan(std):
                return pd.Series(0, index=series.index)
                
            z = (clipped - mean) / std
            if invert: z = -z
            return z.fillna(0) # Neutral if missing
            
        # Value Score (Invert PE, PB, EV) - Average z-scores
        v_z = (z_score(df_scores['pe'], True) + z_score(df_scores['pb'], True) + z_score(df_scores['ev'], True)) / 3.0
        
        # Quality Score (ROE, PM, GM)
        q_z = (z_score(df_scores['roe']) + z_score(df_scores['pm']) + z_score(df_scores['gm'])) / 3.0
        
        # Momentum Score (12M)
        m_z = z_score(df_scores['mom_12m'])
        
        # Low Vol Score (Invert Vol)
        l_z = z_score(df_scores['vol_60d'], True)
        
        df_scores['value_score'] = v_z
        df_scores['quality_score'] = q_z
        df_scores['momentum_score'] = m_z
        df_scores['lowvol_score'] = l_z
        
        df_scores['composite_score'] = (
            v_z * weights['value'] +
            q_z * weights['quality'] +
            m_z * weights['momentum'] +
            l_z * weights['lowvol']
        )
        
        # 5. Persist
        self._persist_run(run_id, as_of, benchmark_name, df_scores)
        
        # Store Prices for charts (only if available)
        if not df_hist.empty:
            self._persist_px(run_id, df_hist)
            
        return ProviderResult(ok=True, data=run_id, meta={"count": len(df_scores)})

    def _persist_run(self, run_id, as_of, benchmark, df):
        conn = duckdb.connect(DB_PATH)
        try:
            # 1. Run Header
            conn.execute(
                "INSERT INTO decision_runs VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, datetime.utcnow(), as_of, benchmark, len(df), "")
            )
            
            # 2. Scores
            # Prepare details JSON
            # We'll just dump raw cols into json
            import json
            
            data_rows = []
            for _, row in df.iterrows():
                details = {
                    "pe": row.get('pe'), "pb": row.get('pb'), "ev": row.get('ev'),
                    "roe": row.get('roe'), "pm": row.get('pm'), "gm": row.get('gm'),
                    "mom_12m": row.get('mom_12m'), "vol_60d": row.get('vol_60d')
                }
                data_rows.append((
                    run_id, row['ticker'], row['name'], row['sector'], row['price'],
                    row['value_score'], row['quality_score'], row['momentum_score'], row['lowvol_score'],
                    row['composite_score'], json.dumps(details)
                ))
            
            conn.executemany(
                """INSERT INTO decision_scores 
                   (run_id, ticker, name, sector, price, value_score, quality_score, momentum_score, lowvol_score, composite_score, score_details_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                data_rows
            )
        except Exception as e:
            logger.error("Failed to persist scores", error=str(e))
            raise e
        finally:
            conn.close()

    def _persist_px(self, run_id, df_hist):
        # df_hist is Wide (Index=Date, Cols=Tickers)
        # We need Long: run_id, date, ticker, px
        
        # Filter to reasonable points? Or store full? 
        # Decision px is likely for sparklines, maybe store weekly?
        # Storing full daily history for 500 stocks * 252 days = 125k rows per run.
        # DuckDB handles this easily.
        
        df_long = df_hist.reset_index().melt(id_vars=df_hist.index.name or "index", var_name="ticker", value_name="px_last")
        # Ensure date col is date
        date_col = df_hist.index.name or "index"
        df_long.rename(columns={date_col: "date"}, inplace=True)
        df_long['run_id'] = run_id
        df_long = df_long.dropna()
        
        conn = duckdb.connect(DB_PATH)
        try:
             # Bulk insert using df registration
             conn.register("df_px_insert", df_long)
             conn.execute("INSERT INTO decision_px SELECT run_id, date, ticker, px_last FROM df_px_insert")
        except Exception as e:
             logger.error("Failed to persist px", error=str(e))
        finally:
             conn.close()
