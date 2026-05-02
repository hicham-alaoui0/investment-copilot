"""
Strategy Advisor Logic.
Deterministically maps user preferences (Horizon, Risk, Objective) and data stats to Strategy Configs.
"""
from typing import Dict, Any, List

# Presets
PRESETS = {
    "BALANCED": {"value": 0.25, "quality": 0.30, "momentum": 0.25, "low_vol": 0.20},
    "DEFENSIVE": {"value": 0.15, "quality": 0.35, "momentum": 0.10, "low_vol": 0.40},
    "TREND": {"value": 0.10, "quality": 0.25, "momentum": 0.45, "low_vol": 0.20},
    "DEEP_VALUE": {"value": 0.50, "quality": 0.25, "momentum": 0.10, "low_vol": 0.15},
}

def recommend_strategy(
    horizon: str,
    risk_tolerance: str,
    objective: str,
    universe_size: int = 50,
    coverage_stats: Dict[str, float] = None,
    user_overrides: Dict[str, Any] = None
) -> Dict[str, Any]:
    """
    Recommend strategy parameters based on inputs.
    
    Args:
        horizon: "Short-term", "Medium-term", "Long-term"
        risk_tolerance: "Low", "Medium", "High"
        objective: "Balanced", "Defensive", "Trend", "Deep value"
        universe_size: Total tickers in universe
        coverage_stats: Dict of missing pct per field (optional)
        user_overrides: Optional overrides
        
    Returns:
        Dict with keys: weights, construction, top_n, max_weight, warnings, rationale_bullets
    """
    warnings = []
    rationale = []
    
    # 1. Determine Preset
    preset_name = "BALANCED"
    
    if objective == "Defensive" or risk_tolerance == "Low":
        preset_name = "DEFENSIVE"
        rationale.append("Defensive profile selected due to Low risk tolerance or Defensive objective.")
    elif objective == "Trend" or horizon == "Short-term":
        preset_name = "TREND"
        rationale.append("Trend profile selected for Short-term/Trend objective.")
    elif objective == "Deep value" and horizon != "Short-term":
        preset_name = "DEEP_VALUE"
        rationale.append("Deep Value profile selected (requires medium/long term horizon).")
    else:
        preset_name = "BALANCED"
        rationale.append("Balanced profile selected as default.")
        
    weights = PRESETS[preset_name].copy()
    
    # 2. Construction Method
    construction = "risk_parity" # Default
    rationale.append("Defaulting to Risk Parity for robust allocation.")
    
    if horizon == "Short-term" and risk_tolerance != "Low":
        construction = "equal_weight"
        rationale.append("Switched to Equal Weight for simplicity in Short-term trading.")
        
    # Check if user requested mean_variance (if passed in overrides, though UI usually sets slider after)
    # We don't have overrides for method input usually, but let's say if it was hypothetical.
    
    # 3. Top N
    top_n = 20
    if horizon == "Short-term":
        top_n = 20
    elif horizon == "Medium-term":
        top_n = 25
    elif horizon == "Long-term":
        top_n = 30
        
    # Clamp to universe
    if top_n > universe_size:
        top_n = max(5, universe_size)
        warnings.append(f"Top N limited to universe size ({universe_size}).")
        
    rationale.append(f"Targeting Top {top_n} holdings based on {horizon} horizon.")

    # 4. Max Weight
    max_weight = 10.0
    if risk_tolerance == "Low":
        max_weight = 10.0
    elif risk_tolerance == "Medium":
        max_weight = 10.0
    elif risk_tolerance == "High":
        max_weight = 12.5
        
    rationale.append(f"Max allocation set to {max_weight}% based on {risk_tolerance} risk tolerance.")

    # 5. Data Awareness (Coverage)
    # If explicit coverage stats provided (missing %)
    # Example: {"COMPOSITE_SCORE": 0.1, "ESTIMATES": 0.5}
    if coverage_stats:
        # Check if critical data is missing significantly
        missing_est = coverage_stats.get("ESTIMATES", 0.0)
        missing_comp = coverage_stats.get("COMPOSITE_SCORE", 0.0)
        
        if missing_est > 0.4 or missing_comp > 0.1:
            # Data quality issues detected
            # Squeeze Momentum -> LowVol
            weights["momentum"] = max(0.0, weights["momentum"] - 0.05)
            weights["low_vol"] = weights["low_vol"] + 0.05
            
            # Force Risk Parity if not already
            if construction != "risk_parity":
                construction = "risk_parity"
                rationale[-1] = "Forced Risk Parity due to data gaps (robustness)."
            else:
                rationale.append("Increased LowVol weight due to detected data gaps.")
                
            warnings.append("Detected significant missing data. Shifted allocation towards Low Volatility.")

    # Normanlize weights just in case
    total_w = sum(weights.values())
    if abs(total_w - 1.0) > 0.001:
        for k in weights:
            weights[k] = weights[k] / total_w
            
    return {
        "weights": weights,
        "construction": construction,
        "top_n": top_n,
        "max_weight": max_weight,
        "warnings": warnings,
        "rationale_bullets": rationale
    }
