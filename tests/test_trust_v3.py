import unittest
from invcopilot.agent.tools_alpha_ai import _apply_trust_sizing

class TestTrustV3(unittest.TestCase):
    
    def test_sector_cap_limit(self):
        # Scenario: Tech is 50% (2x 25%)
        results = [
            {"ticker": "A", "action": "BUY", "confidence": "HIGH", "weight_pct": 25.0, "sector": "Tech", "missing_fields": []},
            {"ticker": "B", "action": "BUY", "confidence": "HIGH", "weight_pct": 25.0, "sector": "Tech", "missing_fields": []}
        ]
        
        # Max Sector = 35%. 
        # Multiplier BUY = 1.2 => 30% each. Total Sugg = 60%.
        # Cap Factor = 35 / 60 = 0.5833
        # Final weights -> 30 * 0.5833 = 17.5 each. Sum = 35.
        # Cash Residual = 100 - 35 = 65.
        
        active, watchlist = _apply_trust_sizing(results, max_weight=50.0, watchlist_mode=True)
        
        # Verify A and B
        res_map = {r["ticker"]: r for r in active}
        self.assertAlmostEqual(res_map["A"]["suggested_weight_pct"], 17.5, places=1)
        self.assertAlmostEqual(res_map["B"]["suggested_weight_pct"], 17.5, places=1)
        
        # Verify CASH
        self.assertIn("CASH", res_map)
        cash_row = res_map["CASH"]
        self.assertAlmostEqual(cash_row["suggested_weight_pct"], 65.0, places=1)
        self.assertEqual(cash_row["action"], "HOLD")

    def test_no_buy_all_cash(self):
        # Scenario: Only WATCH stocks
        results = [
            {"ticker": "A", "action": "WATCH", "confidence": "MED", "weight_pct": 10.0, "sector": "Tech", "missing_fields": []},
            {"ticker": "B", "action": "WATCH", "confidence": "MED", "weight_pct": 10.0, "sector": "Tech", "missing_fields": []}
        ]
        
        # Logic: If 0 BUYs => active_results CLEARED (except maybe CASH row would be 100%?)
        # Let's check code logic:
        # if buy_count == 0:
        #   for p in active: p["sugg"] = 0.0
        #   active = [p for p in active if sugg > 0] => Empty
        #   final_equity_w = 0
        #   cash_w = 100 - 0 = 100.
        #   Append CASH row.
        
        active, watchlist = _apply_trust_sizing(results, max_weight=50.0, watchlist_mode=True)
        
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["ticker"], "CASH")
        self.assertEqual(active[0]["suggested_weight_pct"], 100.0)
        
        # Check standard watchlist population
        self.assertIn("A", watchlist)
        self.assertIn("B", watchlist)

if __name__ == "__main__":
    unittest.main()
