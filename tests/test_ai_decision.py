import unittest
from invcopilot.alpha.ai.decision_policy import apply_decision_policy

class TestDecisionPolicy(unittest.TestCase):
    
    def test_buy_scenario(self):
        row = {
            "scores": {
                "composite": 75,
                "coverage": 85,
                "VALUE": 80,
                "QUALITY": 80,
                "MOMENTUM": 50,
                "OVERLAY": 50,
                "ESTIMATES": 50 # Present
            }
        }
        res = apply_decision_policy(row)
        self.assertEqual(res["action"], "BUY")
        self.assertEqual(res["confidence"], "HIGH")
        # New format check
        self.assertIn("Composite 75.0", res["reasons"])
        
    def test_buy_demotion_to_watch(self):
        # Meets BUY criteria but has low momentum flag
        row = {
            "scores": {
                "composite": 75,
                "coverage": 85, 
                "VALUE": 80,
                "QUALITY": 80, 
                "MOMENTUM": 30, # < 40 Weak Momentum
                "OVERLAY": 50,
                "ESTIMATES": 50
            }
        }
        res = apply_decision_policy(row)
        self.assertEqual(res["action"], "WATCH")
        self.assertIn("weak_momentum", res["risk_flags"])
    
    def test_avoid_scenario(self):
        row = {
            "scores": {
                "composite": 60, # < 65
                "coverage": 85,
                "VALUE": 50,
                "QUALITY": 50
            }
        }
        res = apply_decision_policy(row)
        self.assertEqual(res["action"], "AVOID")
        
    def test_low_coverage_confidence(self):
        # Good scores but low coverage
        row = {
            "scores": {
                "composite": 80,
                "coverage": 65, # < 70 => Cannot be HIGH
                "VALUE": 80,
                "QUALITY": 80,
                "MOMENTUM": 60,
                "OVERLAY": 60
            }
        }
        res = apply_decision_policy(row)
        # Action WATCH because coverage < 70 (BUY requires 70)
        self.assertEqual(res["action"], "WATCH")
        self.assertNotEqual(res["confidence"], "HIGH")
        
    def test_force_low_confidence_avoid(self):
        # Scenario: Coverage < 60 => Force LOW and AVOID
        row = {
            "scores": {
                "composite": 80,
                "coverage": 55, # < 60
                "VALUE": 80,
                "QUALITY": 80,
                "ESTIMATES": 50
            }
        }
        res = apply_decision_policy(row)
        self.assertEqual(res["confidence"], "LOW")
        self.assertEqual(res["action"], "AVOID")

    def test_reason_diversity(self):
        # Ensure reasons list strictly follows Composite + 2 pillars
        row = {
            "scores": {
                "composite": 75,
                "coverage": 85, 
                "VALUE": 80,
                "QUALITY": 70,
                "MOMENTUM": 60,
                "OVERLAY": 90, 
                "ESTIMATES": 50
            }
        }
        res = apply_decision_policy(row)
        reasons = res["reasons"]
        self.assertEqual(len(reasons), 3) # Composite + 2
        self.assertTrue(reasons[0].startswith("Composite"))
        self.assertTrue(any("Value" in r for r in reasons))
        self.assertTrue(any("Quality" in r for r in reasons))
        self.assertFalse(any("Overlay" in r for r in reasons))

if __name__ == "__main__":
    unittest.main()
