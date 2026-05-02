import unittest
from invcopilot.alpha.strategy_advisor import recommend_strategy, PRESETS

class TestStrategyAdvisor(unittest.TestCase):
    
    def test_presets_selection(self):
        # Balanced Default
        rec = recommend_strategy("Medium-term", "Medium", "Balanced")
        self.assertEqual(rec["weights"], PRESETS["BALANCED"])
        self.assertEqual(rec["construction"], "risk_parity")
        
        # Defensive by Risk
        rec = recommend_strategy("Medium-term", "Low", "Balanced")
        self.assertEqual(rec["weights"], PRESETS["DEFENSIVE"])
        
        # Trend by Horizon
        rec = recommend_strategy("Short-term", "High", "Balanced")
        self.assertEqual(rec["weights"], PRESETS["TREND"])
        self.assertEqual(rec["construction"], "equal_weight") # Short-term high risk => equal weight per rules
        
        # Deep Value
        rec = recommend_strategy("Long-term", "Medium", "Deep value")
        self.assertEqual(rec["weights"], PRESETS["DEEP_VALUE"])

    def test_data_awareness(self):
        # Normal
        rec = recommend_strategy("Medium-term", "Medium", "Balanced")
        w_bal = PRESETS["BALANCED"]
        self.assertEqual(rec["weights"]["low_vol"], w_bal["low_vol"])
        
        # With Missing Data > threshold
        cov_stats = {"ESTIMATES": 0.5} # 50% missing estimates
        rec_adj = recommend_strategy("Medium-term", "Medium", "Balanced", coverage_stats=cov_stats)
        
        # Expect shift: Mom -0.05, LowVol +0.05
        # Bal Mom=0.25 -> 0.20
        # Bal LowVol=0.20 -> 0.25
        self.assertAlmostEqual(rec_adj["weights"]["momentum"], 0.20)
        self.assertAlmostEqual(rec_adj["weights"]["low_vol"], 0.25)
        # Check substring using any()
        self.assertTrue(any("Detected significant missing data" in w for w in rec_adj["warnings"]))

    def test_universe_clamp(self):
        # Universe size 10, Request default TopN (which is 20-30 usually)
        rec = recommend_strategy("Medium-term", "Medium", "Balanced", universe_size=10)
        self.assertEqual(rec["top_n"], 10)
        self.assertTrue(any("limited to universe size" in w for w in rec["warnings"]))

if __name__ == "__main__":
    unittest.main()
