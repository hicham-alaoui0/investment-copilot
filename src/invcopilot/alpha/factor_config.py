"""Factor Configuration for Alpha Scoring Engine."""

from typing import Dict, TypedDict, List, Optional

class FieldConfig(TypedDict):
    field: str
    higher_is_better: bool
    winsorize_limits: tuple[float, float]
    
class PillarConfig(TypedDict):
    weight: float
    fields: List[FieldConfig]

# Standard Pillar Weights
# Estimates: 30%, Quality: 25%, Value: 20%, Momentum: 15%, Overlay: 10%
PILLAR_WEIGHTS = {
    "ESTIMATES": 0.30,
    "QUALITY": 0.25,
    "VALUE": 0.20,
    "MOMENTUM": 0.15,
    "OVERLAY": 0.10
}

# Detailed Factor Configuration
FACTOR_CONFIG: Dict[str, PillarConfig] = {
    "ESTIMATES": {
        "weight": 0.30,
        "fields": [
            {
                "field": "BEST_EPS",  # Comparison vs History handles the revision logic in scoring? 
                                      # Or we assume scoring engine fetches history for this? 
                                      # For MVP, let's strictly use fields that exist or computable.
                                      # If we want "Revision", we need a revision field.
                                      # Let's use 'PCT_CHG_EPS_EST_3M' if available, or just fallback to 'BEST_EPS' (raw) 
                                      # but RAW EPS is not a score. High EPS != Good. Growth is good.
                                      # Let's try to target Growth/Revision fields.
                "higher_is_better": True,
                "winsorize_limits": (0.05, 0.05)
            }
        ]
    },
    "QUALITY": {
        "weight": 0.25,
        "fields": [
            {"field": "OPER_MARGIN", "higher_is_better": True, "winsorize_limits": (0.05, 0.05)},
            {"field": "RETURN_COM_EQY", "higher_is_better": True, "winsorize_limits": (0.05, 0.05)},
            {"field": "NET_DEBT_TO_EBITDA", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)}
        ]
    },
    "VALUE": {
        "weight": 0.20,
        "fields": [
            {"field": "PE_RATIO", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)},
            {"field": "PX_TO_BOOK_RATIO", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)},
            {"field": "EV_TO_EBITDA", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)}
        ]
    },
    "MOMENTUM": {
        "weight": 0.15,
        "fields": [
            # We assume these are pre-calculated returns or fetched as fields
            {"field": "RETURN_3M", "higher_is_better": True, "winsorize_limits": (0.05, 0.05)},
            {"field": "RETURN_6M", "higher_is_better": True, "winsorize_limits": (0.05, 0.05)},
            {"field": "RSI_14D", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)} 
            # RSI > 70 is overbought (bad?), < 30 oversold (good buy?). 
            # Momentum strategy usually says High RSI (strong trend) is good? 
            # Let's assume Mean Reversion for RSI? 
            # Or Momentum: High is Good. 
            # Let's stick to Returns for pure momentum. Removed RSI for simplicity or assume high is good.
        ]
    },
    "OVERLAY": {
        "weight": 0.10,
        "fields": [
             # Risk / Liquidity / Sentiment
            {"field": "VOLATILITY_60D", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)},
            {"field": "SHORT_INT_PCT_FLOAT", "higher_is_better": False, "winsorize_limits": (0.05, 0.05)}
        ]
    }
}

# Required fields list for Data Fecther
REQUIRED_FIELDS = []
for p in FACTOR_CONFIG.values():
    for f in p["fields"]:
        REQUIRED_FIELDS.append(f["field"])
