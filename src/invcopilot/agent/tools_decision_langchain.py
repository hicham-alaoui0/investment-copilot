"""LangChain Tools for Decision Scoring Engine."""
import json
import duckdb
from typing import Dict, Any, List, Optional
from datetime import date, datetime
from langchain_core.tools import tool

from invcopilot.logging import get_logger
from invcopilot.storage.duckdb_cache import DB_PATH, PriceCache
from invcopilot.providers.router import ProviderRouter
from invcopilot.decision.scoring import ScoringEngine
from invcopilot.chat.response_schema import TableBlock, ChartBlock
from invcopilot.agent.tools_alpha_langchain import _audit_tool

logger = get_logger(__name__)

# --- Dependencies ---
# Tools must instantiate dependencies on demand or use globals.
# Since Router/Cache are lightweight wrappers around DB/API, we instantiate here.
def _get_engine():
    provider = ProviderRouter()
    cache = PriceCache()
    return ScoringEngine(provider, cache)

@tool
@_audit_tool
def decision_rank_universe(benchmark_index: str = "SPX Index", top_n: int = 20) -> Dict[str, Any]:
    """
    Rank stocks in a universe (e.g. SPX Index) using the Decision Scoring Engine.
    Returns the Top N stocks by Composite Score.
    """
    engine = _get_engine()
    res = engine.score_universe(benchmark_index, date.today())
    
    if not res.ok:
        return {"ok": False, "error": str(res.error)}
        
    run_id = res.data
    
    # Query Results
    try:
        conn = duckdb.connect(DB_PATH)
        df = conn.execute(f"""
            SELECT ticker, name, sector, price, 
                   round(value_score, 2) as value, 
                   round(quality_score, 2) as quality, 
                   round(momentum_score, 2) as mom, 
                   round(lowvol_score, 2) as lowvol,
                   round(composite_score, 2) as total
            FROM decision_scores
            WHERE run_id = '{run_id}'
            ORDER BY composite_score DESC
            LIMIT {top_n}
        """).fetch_df()
        conn.close()
        
        table = TableBlock(
            title=f"Top {top_n} {benchmark_index} Picks",
            columns=df.columns.tolist(),
            rows=df.to_dict(orient="records"),
            data_ref=f"SELECT * FROM decision_scores WHERE run_id = '{run_id}' ORDER BY composite_score DESC"
        )
        
        return {
            "ok": True,
            "summary_md": f"Ranked {benchmark_index}. Top {top_n} results below.",
            "tables": [table],
            "charts": [],
            "meta": {"run_id": run_id}
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}

@tool
@_audit_tool
def decision_score_stock(ticker: str, benchmark_index: str = "SPX Index") -> Dict[str, Any]:
    """
    Score a SINGLE stock relative to a benchmark.
    Useful for "How does AAPL score on Value?".
    """
    ticker = ticker.upper().strip()
    engine = _get_engine()
    
    # We must score the universe to get Z-scores, OR we reuse a recent run?
    # For correctness, z-score needs the peer group.
    # To save time, we can check if we have a recent run for this benchmark (today).
    # If so, just return the row. If not, run universe scoring.
    
    try:
        conn = duckdb.connect(DB_PATH)
        today = date.today().isoformat()
        
        # Check cache
        cached = conn.execute(f"""
            SELECT run_id FROM decision_runs 
            WHERE benchmark_index = '{benchmark_index}' AND as_of = '{today}'
            ORDER BY created_at_utc DESC LIMIT 1
        """).fetchone()
        
        run_id = None
        if cached:
            run_id = cached[0]
            # Check if ticker is in it
            exists = conn.execute(f"SELECT 1 FROM decision_scores WHERE run_id='{run_id}' AND ticker='{ticker}'").fetchone()
            if not exists:
                # Ticker might not be in the index.
                # If we want to score it *relative* to index, we might need to add it to the universe and rescore?
                # Or just fetch its data and apply the saved mean/std from the run?
                # For MVP, if not in universe, we can't score relative easily without stored params.
                # We will just run a custom scoring for [ticker] but that won't have z-scores properly.
                # Let's force a fresh run with the ticker added to universe? Computing...
                # Simpler: just tell user if it's not in index.
                pass
                
        conn.close()
        
        if not run_id:
            # Run fresh (expensive but correct)
            res = engine.score_universe(benchmark_index, date.today())
            if not res.ok: return {"ok": False, "error": str(res.error)}
            run_id = res.data
            
        # Fetch Result
        conn = duckdb.connect(DB_PATH)
        row = conn.execute(f"""
            SELECT * FROM decision_scores WHERE run_id = '{run_id}' AND ticker = '{ticker}'
        """).fetch_df()
        
        if row.empty:
            # OUT OF SAMPLE SCORING LOGIC
            # 1. Fetch population stats
            pop_df = conn.execute(f"SELECT score_details_json FROM decision_scores WHERE run_id='{run_id}'").fetch_df()
            
            if pop_df.empty:
                conn.close()
                return {"ok": False, "error": "Population data missing, cannot score relative."}
            
            # 2. Reconstruct Stats
            raw_data = []
            for j in pop_df['score_details_json']:
                if j: raw_data.append(json.loads(j))
            
            stats_df = pd.DataFrame(raw_data)
            
            # Calculate Mean/Std for each factor
            # Factors: pe, pb, ev, roe, pm, gm, mom_12m, vol_60d
            means = stats_df.mean()
            stds = stats_df.std()
            
            # 3. Fetch Ticker Data
            # Note: We need to instantiate provider/engine logic here or use engine methods if exposed.
            # Engine does not expose "get raw data for one stock".
            # We will manually fetch using provider.
            
            provider = engine.provider
            
            # Ref Data
            from invcopilot.decision import fields as F
            from invcopilot.decision import features
            
            req = F.REQUIRED_FIELDS + F.VALUE_FIELDS + F.QUALITY_FIELDS
            res_ref = provider.get_ref_data([ticker], req)
            if not res_ref.ok: 
                conn.close()
                return {"ok": False, "error": f"Failed to fetch data for {ticker}: {res_ref.error}"}
            
            # History
            start_date = date.today() - timedelta(days=400)
            res_hist = provider.get_history_px([ticker], F.PX_LAST, start_date, date.today())
            
            # 4. Compute Raw Factors
            df_ref = res_ref.data
            def get_f(fld):
                if df_ref.empty or fld not in df_ref.columns: return np.nan
                try: return float(df_ref.iloc[0][fld])
                except: return np.nan
            
            raw_vals = {
                "pe": get_f(F.PE_RATIO), "pb": get_f(F.PB_RATIO), "ev": get_f(F.EV_EBITDA),
                "roe": get_f(F.ROE), "pm": get_f(F.PROF_MARGIN), "gm": get_f(F.GROSS_MARGIN)
            }
            
            df_hist = res_hist.data if res_hist.ok else pd.DataFrame()
            if not df_hist.empty and ticker in df_hist.columns:
                series = df_hist[ticker].dropna()
                mom = features.calculate_momentum(series)
                vol = features.calculate_volatility(series)
                px_last = series.iloc[-1]
                raw_vals["mom_12m"] = mom.get("mom_12m", np.nan)
                raw_vals["vol_60d"] = vol.get("vol_60d", np.nan)
            else:
                raw_vals["mom_12m"] = np.nan
                raw_vals["vol_60d"] = np.nan
                px_last = np.nan
                
            # 5. Z-Score against Population
            def calc_z(key, invert=False):
                val = raw_vals.get(key)
                m = means.get(key)
                s = stds.get(key)
                if pd.isna(val) or pd.isna(m) or pd.isna(s) or s == 0:
                    return 0.0
                z = (val - m) / s
                # Clip to reasonable range to match engine
                z = max(min(z, 3.0), -3.0) 
                return -z if invert else z
                
            v_z = (calc_z('pe', True) + calc_z('pb', True) + calc_z('ev', True)) / 3.0
            q_z = (calc_z('roe') + calc_z('pm') + calc_z('gm')) / 3.0
            m_z = calc_z('mom_12m')
            l_z = calc_z('vol_60d', True)
            
            # Weights (Standard)
            # Default: Value 0.25, Quality 0.25, Momentum 0.30, LowVol 0.20
            comp = (v_z * 0.25) + (q_z * 0.25) + (m_z * 0.30) + (l_z * 0.20)
            
            # Mock Row
            row = pd.DataFrame([{
                "ticker": ticker,
                "composite_score": comp,
                "value_score": v_z,
                "quality_score": q_z,
                "momentum_score": m_z,
                "lowvol_score": l_z
            }])
            
            # Note: We do NOT insert into DB to avoid polluting the "official" run.
            # But we could return it.
        else:
            # Row found in DB
            pass
            
        # Parse Details
        details = json.loads(row.iloc[0]['score_details_json'])
        
        # Breakdown Table
        breakdown = [
            {"Factor": "Value", "Score": round(row.iloc[0]['value_score'], 2)},
            {"Factor": "Quality", "Score": round(row.iloc[0]['quality_score'], 2)},
            {"Factor": "Momentum", "Score": round(row.iloc[0]['momentum_score'], 2)},
            {"Factor": "Low Vol", "Score": round(row.iloc[0]['lowvol_score'], 2)},
            {"Factor": "Composite", "Score": round(row.iloc[0]['composite_score'], 2)},
        ]
        
        tbl = TableBlock(
            title=f"Score Breakdown: {ticker}",
            columns=["Factor", "Score"],
            rows=breakdown
        )
        
        # Price Chart (History)
        # Check if we have price data
        px_ref = f"SELECT date, px_last FROM decision_px WHERE run_id='{run_id}' AND ticker='{ticker}' ORDER BY date"
        has_px = conn.execute(f"SELECT 1 FROM decision_px WHERE run_id='{run_id}' AND ticker='{ticker}' LIMIT 1").fetchone()
        
        charts = []
        if has_px:
            charts.append(ChartBlock(
                title=f"{ticker} Price History (1Y)",
                kind="line",
                x="date",
                y="px_last",
                data_ref=px_ref
            ))
            
        conn.close()
        
        return {
            "ok": True,
            "summary_md": f"**{ticker}** Score: {row.iloc[0]['composite_score']:.2f} (vs {benchmark_index})",
            "tables": [tbl],
            "charts": charts,
            "meta": {"run_id": run_id}
        }
        
    except Exception as e:
        return {"ok": False, "error": str(e)}

@tool
@_audit_tool
def decision_compare_stocks(tickers: List[str], benchmark_index: str = "SPX Index") -> Dict[str, Any]:
    """
    Compare multiple stocks side-by-side using Decision Scores.
    """
    # Just run rank_universe then filter?
    # Or score list?
    # If list is small, better to just query existing runs or run universe.
    # Let's check available run and filter.
    
    # Ideally we'd ensure they are updated.
    # For now, simplistic approach: reuse recent run.
    
    conn = duckdb.connect(DB_PATH)
    today = date.today().isoformat()
    cached = conn.execute(f"""
        SELECT run_id FROM decision_runs 
        WHERE benchmark_index = '{benchmark_index}' AND as_of = '{today}'
        ORDER BY created_at_utc DESC LIMIT 1
    """).fetchone()
    conn.close()
    
    run_id = None
    if cached:
        run_id = cached[0]
    else:
        # Run fresh
        engine = _get_engine()
        res = engine.score_universe(benchmark_index, date.today())
        if not res.ok: return {"ok": False, "error": str(res.error)}
        run_id = res.data
        
    # Query specific tickers
    safe_tickers = [t.upper().strip() for t in tickers]
    ticker_str = "', '".join(safe_tickers)
    
    conn = duckdb.connect(DB_PATH)
    df = conn.execute(f"""
        SELECT ticker, composite_score, value_score, quality_score, momentum_score, lowvol_score
        FROM decision_scores
        WHERE run_id = '{run_id}' AND ticker IN ('{ticker_str}')
    """).fetch_df()
    conn.close()
    
    if df.empty:
        return {"ok": False, "error": "No data found for requested tickers in index."}
        
    tbl = TableBlock(
        title="Comparison",
        columns=df.columns.tolist(),
        rows=df.to_dict(orient="records")
    )
    
    return {
        "ok": True,
        "summary_md": f"Comparison of {len(df)} stocks.",
        "tables": [tbl],
        "charts": []
    }
