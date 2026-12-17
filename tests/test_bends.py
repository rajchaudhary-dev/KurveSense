"""Synthetic radius, noise, sparse-node, and corridor-joining tests for bend detection."""

import math
import random
import unittest

from prep.config import load_config
from prep.roads import join_ways_into_corridors, resample_polyline
from prep.bends import detect_bends_on_samples


def make_synthetic_arc(
    radius_m: float,
    arc_angle_deg: float = 60.0,
    lead_m: float = 100.0,
    vertex_step_m: float = 10.0,
    noise_std_m: float = 0.0,
    seed: int = 42,
) -> list[tuple[float, float]]:
    """Build a straight lead-in, a circular arc of `radius_m`, and a straight lead-out."""
    rng = random.Random(seed)
    pts: list[tuple[float, float]] = []

    # Straight lead-in along +x from -lead_m to 0, ending at (0, 0) tangent to +x
    n_lead = max(1, int(round(lead_m / vertex_step_m)))
    for i in range(n_lead):
        x = -lead_m + i * (lead_m / n_lead)
        y = 0.0
        pts.append((x, y))

    # Circular arc curving left (+y) centered at (0, radius_m)
    arc_len = radius_m * math.radians(arc_angle_deg)
    n_arc = max(2, int(round(arc_len / vertex_step_m)))
    for i in range(n_arc + 1):
        theta = -math.pi / 2.0 + (i / n_arc) * math.radians(arc_angle_deg)
        x = radius_m * math.cos(theta)
        y = radius_m + radius_m * math.sin(theta)
        if noise_std_m > 0:
            x += rng.gauss(0.0, noise_std_m)
            y += rng.gauss(0.0, noise_std_m)
        pts.append((x, y))

    # Straight lead-out tangent to end of arc
    end_theta = -math.pi / 2.0 + math.radians(arc_angle_deg)
    tx = -math.sin(end_theta)
    ty = math.cos(end_theta)
    last_x = radius_m * math.cos(end_theta)
    last_y = radius_m + radius_m * math.sin(end_theta)
    for i in range(1, n_lead + 1):
        d = i * (lead_m / n_lead)
        pts.append((last_x + d * tx, last_y + d * ty))

    return pts


class TestBendDetection(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_config()

    def test_synthetic_arcs_with_2m_noise(self) -> None:
        """Radius error on 50, 100, 200, 300 m arcs with 2.0 m std-dev noise must be < 15%."""
        noise_std = 2.0
        step_m = float(self.cfg["resample_step_m"])
        for radius in (50.0, 100.0, 200.0, 300.0):
            with self.subTest(radius_m=radius, noise_std_m=noise_std):
                pts = make_synthetic_arc(
                    radius_m=radius,
                    arc_angle_deg=60.0,
                    lead_m=120.0,
                    vertex_step_m=10.0,
                    noise_std_m=noise_std,
                    seed=42,
                )
                samples = resample_polyline(pts, step_m=step_m)
                bends = detect_bends_on_samples(samples, self.cfg)
                self.assertEqual(len(bends), 1, f"Expected 1 bend for R={radius} m, got {len(bends)}: {bends}")
                err = abs(bends[0]["radius_m"] - radius) / radius
                self.assertLess(
                    err,
                    0.15,
                    f"R={radius} m -> measured {bends[0]['radius_m']} m (error {err:.1%} >= 15%)",
                )

    def test_sparse_50m_points_flagged_low_confidence(self) -> None:
        """Arcs with sparse vertices > 50 m apart should be detected and flagged low confidence."""
        step_m = float(self.cfg["resample_step_m"])
        for radius in (100.0, 200.0, 300.0):
            with self.subTest(radius_m=radius):
                pts = make_synthetic_arc(
                    radius_m=radius,
                    arc_angle_deg=70.0,
                    lead_m=120.0,
                    vertex_step_m=55.0,
                    noise_std_m=0.0,
                )
                samples = resample_polyline(pts, step_m=step_m)
                bends = detect_bends_on_samples(samples, self.cfg)
                self.assertGreaterEqual(len(bends), 1, f"Expected bend for sparse R={radius} m")
                self.assertEqual(bends[0]["confidence"], "low")

    def test_straight_road_has_no_bends(self) -> None:
        pts = [(i * 10.0, 0.0) for i in range(50)]
        samples = resample_polyline(pts, step_m=float(self.cfg["resample_step_m"]))
        bends = detect_bends_on_samples(samples, self.cfg)
        self.assertEqual(bends, [])

    def test_gentle_under_15_deg_not_flagged(self) -> None:
        pts = make_synthetic_arc(radius_m=200.0, arc_angle_deg=10.0, lead_m=100.0, vertex_step_m=10.0)
        samples = resample_polyline(pts, step_m=float(self.cfg["resample_step_m"]))
        bends = detect_bends_on_samples(samples, self.cfg)
        self.assertEqual(bends, [])

    def test_corridor_joining_preserves_bend_at_way_boundary(self) -> None:
        """A bend split across two OSM ways with the same ref should join into one corridor."""
        pts = make_synthetic_arc(radius_m=100.0, arc_angle_deg=60.0, lead_m=100.0, vertex_step_m=10.0)
        mid = len(pts) // 2
        nodes_xy = {i + 1: pt for i, pt in enumerate(pts)}
        ways = [
            {
                "way_id": 1001,
                "nodes": list(range(1, mid + 2)),
                "highway": "secondary",
                "name": "Test Road",
                "ref": "SH-5",
                "maxspeed_kmh": None,
                "assumed_desired_speed_kmh": 60,
            },
            {
                "way_id": 1002,
                "nodes": list(range(mid + 1, len(pts) + 1)),
                "highway": "secondary",
                "name": "Test Road",
                "ref": "SH-5",
                "maxspeed_kmh": None,
                "assumed_desired_speed_kmh": 60,
            },
        ]
        corridors = join_ways_into_corridors(ways, nodes_xy)
        self.assertEqual(len(corridors), 1)
        samples = resample_polyline([nodes_xy[n] for n in corridors[0]["node_ids"]], step_m=10.0)
        bends = detect_bends_on_samples(samples, self.cfg, corridor_meta=corridors[0])
        self.assertEqual(len(bends), 1)

    def test_t_junction_turn_not_flagged_as_bend(self) -> None:
        """A sharp turn concentrated at a 3-arm T-junction node must be a junction, not a bend."""
        # Road turns 75 deg at node at dist=150 m where a 3rd road arm joins
        pts = [(0.0, 0.0), (150.0, 0.0), (150.0 + 150.0 * math.cos(math.radians(75)), 150.0 * math.sin(math.radians(75)))]
        samples = resample_polyline(pts, step_m=10.0)
        juncs = [{"corridor_id": "test", "node_id": 999, "dist_m": 150.0, "arms": 3}]
        bends = detect_bends_on_samples(samples, self.cfg, junction_dists=juncs)
        self.assertEqual(bends, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
