"""Tests for hard-braking detection, hotspot clustering, and simulation accuracy."""

import unittest

from prep.config import load_config
from prep.validate_hotspots import (
    cluster_hotspots,
    detect_hard_braking_events,
    evaluate_fleet_accuracy,
)


class TestHotspots(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_config()
        cls.origin = {"lat0": 26.45, "lon0": 82.55}

    def test_single_vehicle_repeating_does_not_flag_hotspot(self) -> None:
        """One vehicle braking hard 5 times at the same spot must NOT flag an Unsafe hotspot."""
        trips = []
        for k in range(5):
            trips.append(
                {
                    "trip_id": f"repeat_{k}",
                    "vehicle_id": "SAME-VEH-01",
                    "points": [
                        {"timestamp": f"2026-12-0{k+1}T09:00:00+00:00", "lat": 26.4500, "lon": 82.5500, "speed_kmh": 60.0},
                        {"timestamp": f"2026-12-0{k+1}T09:00:01+00:00", "lat": 26.4501, "lon": 82.5500, "speed_kmh": 45.0},
                    ],
                }
            )
        events = detect_hard_braking_events(trips, self.cfg, self.origin)
        self.assertEqual(len(events), 5)
        hotspots = cluster_hotspots(events, self.cfg)
        self.assertEqual(hotspots, [])

    def test_ignores_gaps_low_speed_and_impossible_jumps(self) -> None:
        """Ignore dt > 2s, speed < 20 km/h, and impossible jumps (> 12 m/s^2)."""
        trips = [
            {
                "trip_id": "filters",
                "vehicle_id": "V1",
                "points": [
                    # dt = 4s (> 2s) -> ignore
                    {"timestamp": "2026-12-01T09:00:00+00:00", "lat": 26.4500, "lon": 82.5500, "speed_kmh": 60.0},
                    {"timestamp": "2026-12-01T09:00:04+00:00", "lat": 26.4502, "lon": 82.5500, "speed_kmh": 30.0},
                    # speed < 20 km/h -> ignore
                    {"timestamp": "2026-12-01T09:00:08+00:00", "lat": 26.4503, "lon": 82.5500, "speed_kmh": 18.0},
                    {"timestamp": "2026-12-01T09:00:09+00:00", "lat": 26.45035, "lon": 82.5500, "speed_kmh": 5.0},
                    # impossible jump (80 -> 20 in 1s = 16.7 m/s^2) -> ignore
                    {"timestamp": "2026-12-01T09:00:10+00:00", "lat": 26.4505, "lon": 82.5500, "speed_kmh": 80.0},
                    {"timestamp": "2026-12-01T09:00:11+00:00", "lat": 26.4506, "lon": 82.5500, "speed_kmh": 20.0},
                ],
            }
        ]
        events = detect_hard_braking_events(trips, self.cfg, self.origin)
        self.assertEqual(events, [])

    def test_fleet_simulation_accuracy(self) -> None:
        """Simulated 35-vehicle fleet should find all injected hotspots with zero false flags."""
        res = evaluate_fleet_accuracy()
        self.assertGreaterEqual(res["true_positives"], 3)
        self.assertEqual(res["false_positives"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
