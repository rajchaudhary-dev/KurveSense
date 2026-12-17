"""Tests for physics-based GPS simulator speed behaviour."""

import json
import random
import unittest

from prep.config import ROOT_DIR, load_config
from prep.simulate import simulate_trip_on_corridor


class TestSimulator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_config()
        with open(ROOT_DIR / "web" / "data" / "roads.json", "r", encoding="utf-8") as f:
            roads = json.load(f)
        with open(ROOT_DIR / "web" / "data" / "bends.json", "r", encoding="utf-8") as f:
            bends = json.load(f)
        cls.origin = roads["origin"]
        cls.corridors = {c["corridor_id"]: c for c in roads["corridors"]}
        cls.bends_by_corr: dict[str, list[dict]] = {}
        for b in bends["bends"]:
            cls.bends_by_corr.setdefault(b["corridor_id"], []).append(b)

    def test_normal_rider_never_exceeds_safe_speed_by_2kmh_inside_bend(self) -> None:
        """Normal riders must not exceed safe speed by > 2 km/h inside any bend (before GPS noise)."""
        rng = random.Random(42)
        checked_bends = 0
        # Test across top 5 corridors with bends
        cids = sorted(
            [cid for cid, bs in self.bends_by_corr.items() if len(bs) >= 2 and self.corridors[cid]["length_m"] >= 600],
            key=lambda c: len(self.bends_by_corr[c]),
            reverse=True,
        )[:5]
        for idx, cid in enumerate(cids):
            corr = self.corridors[cid]
            cbends = self.bends_by_corr[cid]
            trip = simulate_trip_on_corridor(
                corr=corr,
                cbends=cbends,
                origin=self.origin,
                rider_type="normal",
                trip_id=f"test_norm_{idx}",
                vehicle_id=f"V{idx}",
                cfg=self.cfg,
                rng=rng,
            )
            for pt in trip["points"]:
                d = pt["dist_m"]
                for b in cbends:
                    if b["start_dist_m"] <= d <= b["end_dist_m"]:
                        checked_bends += 1
                        self.assertLessEqual(
                            pt["clean_speed_kmh"],
                            b["safe_speed_dry_kmh"] + 2.0,
                            f"Corridor {cid} bend {b['bend_id']} at d={d}: "
                            f"clean_speed={pt['clean_speed_kmh']} > safe={b['safe_speed_dry_kmh']} + 2",
                        )
        self.assertGreater(checked_bends, 10)

    def test_overspeeder_exceeds_safe_speed_inside_bend(self) -> None:
        """Overspeeders should exceed safe speed inside speed-reducing bends."""
        rng = random.Random(42)
        cid = max(self.bends_by_corr, key=lambda c: len(self.bends_by_corr[c]))
        cbends = [b for b in self.bends_by_corr[cid] if b["safe_speed_dry_kmh"] < b["road_speed_cap_kmh"]]
        trip = simulate_trip_on_corridor(
            corr=self.corridors[cid],
            cbends=cbends,
            origin=self.origin,
            rider_type="overspeeder",
            trip_id="test_over",
            vehicle_id="V_OVER",
            cfg=self.cfg,
            rng=rng,
        )
        over_hits = 0
        for pt in trip["points"]:
            for b in cbends:
                if b["start_dist_m"] <= pt["dist_m"] <= b["end_dist_m"]:
                    if pt["clean_speed_kmh"] > b["safe_speed_dry_kmh"] + 2.0:
                        over_hits += 1
        self.assertGreater(over_hits, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
