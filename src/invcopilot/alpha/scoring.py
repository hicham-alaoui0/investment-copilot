"""Alpha Scoring Engine (Robust)."""
import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Any
from invcopilot.logging import get_logger
from invcopilot.alpha.factor_config import FACTOR_CONFIG, PillarConfig

logger = get_logger(__name__)

class ScoreEngine:
    """
    Processing engine for cross-sectional ranking and scoring.
    Implements Median-based Z-Scores and Pillar aggregation.
    """
    
    def winsorize(self, series: pd.Series, limits: Tuple[float, float] = (0.05, 0.05)) -> pd.Series:
        """Clip outliers at percentiles."""
        if series.empty: return series
        lower = series.quantile(limits[0])
        upper = series.quantile(1.0 - limits[1])
        return series.clip(lower, upper)
        
    def robust_zscore(self, series: pd.Series) -> pd.Series:
        """Compute Median-based Z-Score (Robust to outliers)."""
        if series.empty: return series
        median = series.median()
        # Median Absolute Deviation
        mad = (series - median).abs().median()
        
        if mad == 0: return series - median # Avoid div by zero
        
        # Consistent estimator for sigma is 1.4826 * MAD
        sigma = 1.4826 * mad
        z = (series - median) / sigma
        
        # Cap at +/- 3
        return z.clip(-3, 3)

    def score_percentile(self, series: pd.Series, higher_is_better: bool = True) -> pd.Series:
        """Compute Percentile Rank (0-100)."""
        if series.empty: return series
        # rank(pct=True) gives 0..1
        ranks = series.rank(pct=True, ascending=higher_is_better)
        return ranks * 100.0

    def calculate_scores(
        self, 
        alpha_panel: pd.DataFrame,
        pillar_weights: (Dict[str, float] | None) = None
    ) -> pd.DataFrame:
        """
        Main pipeline: Winsorize -> Robust Z-Score -> Pillar Aggregation -> Composite.
        Handles missing data by renormalizing weights.
        Args:
            alpha_panel: Dataframe with all required columns.
            pillar_weights: Optional overrides for pillar weights {PillarName: Weight}.
        """
        results = pd.DataFrame(index=alpha_panel.index)
        transparency_meta = {} 
        
        # Track effective weights for normalization
        pillar_scores_df = pd.DataFrame(index=alpha_panel.index)
        pillar_weights_used = pd.Series(0.0, index=alpha_panel.index) 
        
        for pillar_name, config in FACTOR_CONFIG.items():
            
            # --- 1. Calculate Single Pillar Score ---
            pillar_field_scores = []
            valid_weights = []
            
            field_z_scores = pd.DataFrame(index=alpha_panel.index)
            
            for f_cfg in config["fields"]:
                fname = f_cfg["field"]
                if fname not in alpha_panel.columns:
                    logger.warning(f"Field {fname} missing from panel", pillar=pillar_name)
                    field_z_scores[fname] = np.nan
                    continue
                
                raw = alpha_panel[fname]
                
                # Winsorize
                clean = self.winsorize(raw, f_cfg["winsorize_limits"])
                
                # Z-Score
                z = self.robust_zscore(clean)
                
                # Directionality
                if not f_cfg["higher_is_better"]:
                    z = -z
                    
                field_z_scores[fname] = z
            
            # Aggregation for Pillar (Mean of available Z-scores)
            pillar_z = field_z_scores.mean(axis=1, skipna=True)
            
            # Convert Pillar Z to 0-100 Score
            pillar_display = self.score_percentile(pillar_z, higher_is_better=True)
            
            # Store
            pillar_scores_df[pillar_name] = pillar_display
            results[f"{pillar_name}_SCORE"] = pillar_display 
            
            # Add to Composite
            # Determine Weight: Override > Config > Default
            w = config["weight"]
            if pillar_weights and pillar_name in pillar_weights:
                w = pillar_weights[pillar_name]
                
            not_na_mask = pillar_display.notna()
            
            # Accumulate Weighted Score
            current_composite = results.get("COMPOSITE_SCORE", 0.0)
            
            # Only add where valid
            contrib = pillar_display.fillna(0.0) * w
            
            if "COMPOSITE_SCORE" not in results:
                results["COMPOSITE_SCORE"] = 0.0
                
            results.loc[not_na_mask, "COMPOSITE_SCORE"] += contrib[not_na_mask]
            
            # Track sum of weights for renormalization
            pillar_weights_used.loc[not_na_mask] += w

        # --- 2. Final Renormalization ---
        has_score = pillar_weights_used > 0
        results.loc[has_score, "COMPOSITE_SCORE"] /= pillar_weights_used[has_score]
        
        # --- 3. Coverage Metrics ---
        all_cols = [f["field"] for p in FACTOR_CONFIG.values() for f in p["fields"]]
        present_cols = [c for c in all_cols if c in alpha_panel.columns]
        
        available_count = alpha_panel[present_cols].notna().sum(axis=1)
        dataset_size = len(all_cols)
        results["COVERAGE_PCT"] = (available_count / dataset_size * 100).round(1)
        
        return results

