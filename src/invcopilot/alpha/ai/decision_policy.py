"""deterministic decision policy for Alpha selection."""
from typing import Dict, Any, List

def apply_decision_policy(row: Dict[str, Any]) -> Dict[str, Any]:
    """
    Apply deterministic rules to generate BUY/WATCH/AVOID signal.
    
    Input row expected keys:
    - composite: float (0-100)
    - coverage: float (0-100)
    - scores: dict of pillar scores (value, quality, momentum, overlay) or fields like VALUE_SCORE...
    - raw or scores dict should be accessible.
    
    Returns:
    {
      "action": "BUY" | "WATCH" | "AVOID",
      "confidence": "HIGH" | "MED" | "LOW",
      "reasons": [...],
      "risk_flags": [...],
      "missing_fields": [...]
    }
    """
    # Helper for safe float conversion
    def _to_float(val):
        try:
            return float(val) if val is not None else 0.0
        except (ValueError, TypeError):
            return 0.0

    # 1. Extract Metrics
    composite = _to_float(row.get("scores", {}).get("composite") or row.get("composite_score"))
    coverage = _to_float(row.get("scores", {}).get("coverage") or row.get("coverage_pct"))
    
    # Pillar Scores
    # We might receive them in "scores" dict or flat
    pillar_map = {
        "value": _to_float(row.get("scores", {}).get("VALUE") or row.get("VALUE_SCORE")),
        "quality": _to_float(row.get("scores", {}).get("QUALITY") or row.get("QUALITY_SCORE")),
        "momentum": _to_float(row.get("scores", {}).get("MOMENTUM") or row.get("MOMENTUM_SCORE")),
        "overlay": _to_float(row.get("scores", {}).get("OVERLAY") or row.get("OVERLAY_SCORE"))
    }
    
    # Estimates missing?
    est_score_raw = row.get("scores", {}).get("ESTIMATES") 
    estimates_missing = (est_score_raw is None)
    
    # For reasons generation, we might want the float value of estimates too
    if not estimates_missing:
        # We don't store it in pillar_map by default per old code, but let's keep it safe
        pass
    
    # 2. Risk Flags
    risk_flags = []
    
    if pillar_map["momentum"] < 40: risk_flags.append("weak_momentum")
    if pillar_map["value"] < 30: risk_flags.append("expensive_value")
    if pillar_map["overlay"] < 40: risk_flags.append("overlay_flag")
    if coverage < 70: risk_flags.append("low_coverage")
    if estimates_missing: risk_flags.append("estimates_missing")
    
    # Count pillars >= 75 and < 35
    pillars_ge_75 = sum(1 for v in pillar_map.values() if v and v >= 75)
    pillars_lt_35 = sum(1 for v in pillar_map.values() if v and v < 35)
    
    # 3. Action Rules
    action = "WATCH" # Default
    
    # BUY: composite>=72 AND coverage>=70 AND count(pillar>=75)>=2
    if composite >= 72 and coverage >= 70 and pillars_ge_75 >= 2:
        action = "BUY"
        
    # AVOID: composite<65 OR coverage<60 OR (count(pillar<35)>=2)
    if composite < 65 or coverage < 60 or pillars_lt_35 >= 2:
        action = "AVOID"
        
    # WATCH fallback criteria (explicit per prompt)
    # WATCH if composite>=65 but (momentum<40 OR value<30 OR estimates missing OR overlay<40 OR coverage<70)
    # The AVOID rule takes precedence (e.g. if composite < 65).
    # If action was tentatively BUY, checking if it should be downgraded to WATCH?
    # Prompt implies BUY criteria is strict. If not BUY and not AVOID, it is WATCH?
    # Actually prompt says: WATCH if ...
    # Logic:
    # IF AVOID condition met -> AVOID
    # ELIF BUY condition met -> BUY
    # ELSE -> WATCH?
    # Let's check if BUY and WATCH overlap.
    # BUY requires no critical flags explicit? No, "BUY if ...".
    # But WATCH "if composite>=65 but (flags)".
    # If composite=75, coverage=70, pillars_ge_75=2 -> BUY.
    # But if momentum<40?
    # WATCH rule says: "WATCH if composite>=65 but (momentum<40 ...)"
    # This implies flags downgrade BUY to WATCH.
    # So:
    # 1. Determine base viability (Composite >= 65, Coverage >= 60). Else AVOID.
    # 2. Check BUY criteria.
    # 3. Check Warning/Risk flags that force WATCH.
    
    # Refined Logic:
    if action == "BUY":
        # Check specific downgrades
        downgrade = False
        if pillar_map["momentum"] < 40: downgrade = True
        if pillar_map["value"] < 30: downgrade = True
        if estimates_missing: downgrade = True
        if pillar_map["overlay"] < 40: downgrade = True
        if coverage < 70: downgrade = True # (This is already checked in BUY, but for completeness)
        
        if downgrade:
            action = "WATCH"
            
    # 4. Confidence
    # HIGH if coverage>=80 and composite>=72 and no critical flags (risks)
    # MED if coverage>=70 and composite>=68
    # LOW otherwise
    # PLUS: coverage < 70% => confidence cannot be HIGH
    # PLUS: coverage < 60% => force LOW
    
    confidence = "LOW"
    
    if coverage < 60:
        confidence = "LOW"
    else:
        # Base logic
        if coverage >= 80 and composite >= 72 and not risk_flags:
            confidence = "HIGH"
        elif coverage >= 70 and composite >= 68:
            confidence = "MED"
        else:
            confidence = "LOW"
            
        # Override: coverage < 70 => cannot be HIGH
        if coverage < 70 and confidence == "HIGH":
            confidence = "MED" # Downgrade
            
    # Calculate Margins
    # BUY Cutoffs: Composite 72, Coverage 70
    composite_margin = composite - 72.0
    coverage_margin = coverage - 70.0
    
    # If Confidence is LOW, action cannot be BUY. Force WATCH.
    if action == "BUY" and confidence == "LOW":
        action = "WATCH"
        
    return {
        "action": action,
        "confidence": confidence,
        "reasons": _generate_reasons(row, action, pillar_map, composite_margin, coverage_margin),
        "risk_flags": risk_flags, 
        "missing_fields": row.get("missing_fields", []),
        "margins": {
            "composite_margin": composite_margin,
            "coverage_margin": coverage_margin
        }
    }

def _generate_reasons(row, action, pillar_map, comp_margin, cov_margin):
    # Helper to generate structured reasons
    # Constraint: Composite + 2 supporting pillars.
    # Updated: Include margin info.
    
    # Helper for safe float conversion
    def _safe_float(v):
        try: return float(v)
        except: return 0.0

    reasons = []
    
    composite = _safe_float(row.get("scores", {}).get("composite") or row.get("composite_score"))
    
    # Format: "Composite 75.4 (+3.4 vs BUY)"
    # Or just "Composite 75.4" and add separate reason "Above BUY cutoff by +3.4"
    # User request: LLM must include "Above BUY cutoff by +X".
    # Policy returns structured reasons. Let's append strings.
    
    reasons.append(f"Composite {composite:.1f}")
    
    if action == "BUY":
        reasons.append(f"Above BUY cutoff by +{comp_margin:.1f}")
        
    # Priority Order (excluding Overlay from top priority)
    est_score_raw = row.get("scores", {}).get("ESTIMATES")
    est_score = _safe_float(est_score_raw) if est_score_raw is not None else None
    
    candidates = []
    for k, v in pillar_map.items():
        if k == "overlay": continue
        if v: candidates.append((k, v))
        
    if est_score is not None:
        candidates.append(("estimates", est_score))
        
    # Sort by score desc
    candidates.sort(key=lambda x: x[1], reverse=True)
    
    # Add top 2
    for p, v in candidates[:2]:
        reasons.append(f"{p.title()} {v:.1f}")
        
    return reasons
