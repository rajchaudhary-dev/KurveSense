"""Tests for M4 district road-safety screening."""

import unittest

from prep.config import load_config
from prep.screen import _forward_arriving_speeds, score_bend_site


class TestDistrictScreening(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_config()

    def test_context_multiplier_caps_at_1_5(self) -> None:
        """School (1.3) * village (1.2) * junction (1.2) = 1.872 must be capped at 1.5."""
        bend = {
            "bend_id": "b1",
            "radius_m": 60.0,
            "safe_speed_dry_kmh": 30.0,
            "confidence": "normal",
            "low_confidence_reasons": [],
        }
        res = score_bend_site(bend, 70.0, 70.0, True, True, True, self.cfg)
        self.assertEqual(res["context_multiplier"], 1.5)
        self.assertEqual(res["delta_v_kmh"], 40.0)
        self.assertEqual(res["score"], 150.0)

    def test_two_directional_arriving_speeds(self) -> None:
        """Closely spaced bends should reduce arriving speed in the downstream direction."""
        bends = [
            {"bend_id": "b1", "start_dist_m": 500.0, "end_dist_m": 560.0, "safe_speed_dry_kmh": 30.0},
            {"bend_id": "b2", "start_dist_m": 620.0, "end_dist_m": 680.0, "safe_speed_dry_kmh": 35.0},
        ]
        fwd = _forward_arriving_speeds(1200.0, bends, 70.0 / 3.6, 0.8, 1.5, reverse=False)
        rev = _forward_arriving_speeds(1200.0, bends, 70.0 / 3.6, 0.8, 1.5, reverse=True)
        # Approaching b2 in forward direction is limited by exiting b1 only 60 m earlier
        self.assertLess(fwd["b2"], 70.0)
        # Approaching b2 in reverse direction has 520 m straightaway -> reaches 70 km/h
        self.assertAlmostEqual(rev["b2"], 70.0, delta=1.5)

    def test_low_confidence_bend_retains_label(self) -> None:
        bend = {
            "bend_id": "b_low",
            "radius_m": 80.0,
            "safe_speed_dry_kmh": 39.0,
            "confidence": "low",
            "low_confidence_reasons": ["sparse_osm_nodes>50m"],
        }
        res = score_bend_site(bend, 60.0, 60.0, False, False, False, self.cfg)
        self.assertEqual(res["confidence"], "low")
        self.assertIn("LOW CONFIDENCE", res["reasons"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
