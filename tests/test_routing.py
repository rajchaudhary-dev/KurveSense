"""Tests for one-way-aware OSM routing graph and Dijkstra shortest path."""

import heapq
import json
import unittest

from prep.config import ROOT_DIR


def dijkstra(adj: dict[str, list], start: str, goal: str) -> list[str] | None:
    """Return shortest node path from start to goal, or None if unreachable."""
    dist: dict[str, float] = {start: 0.0}
    prev: dict[str, str] = {}
    pq: list[tuple[float, str]] = [(0.0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == goal:
            path = []
            cur: str | None = goal
            while cur is not None:
                path.append(cur)
                cur = prev.get(cur)
            return list(reversed(path))
        if d > dist.get(u, float("inf")):
            continue
        for edge in adj.get(u, []):
            v, w = edge[0], edge[1]
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    return None


class TestRoutingGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(ROOT_DIR / "web" / "data" / "graph.json", "r", encoding="utf-8") as f:
            g = json.load(f)
        cls.nodes = g["nodes"]
        cls.adj = g["adj"]
        with open(ROOT_DIR / "web" / "data" / "roads.json", "r", encoding="utf-8") as f:
            cls.corridors = json.load(f)["corridors"]

    def test_route_with_junction_turn(self) -> None:
        """Dijkstra should route across a shared junction node from one corridor to another."""
        # Find two corridors sharing a node where both have >= 5 nodes
        node_to_corrs: dict[str, list[dict]] = {}
        for c in self.corridors:
            if len(c["node_ids"]) < 5:
                continue
            for nid in c["node_ids"]:
                node_to_corrs.setdefault(str(nid), []).append(c)

        pair = None
        for nid, cs in node_to_corrs.items():
            if len(cs) >= 2:
                pair = (nid, cs[0], cs[1])
                break
        self.assertIsNotNone(pair, "Expected at least one shared junction between corridors")
        j_nid, c1, c2 = pair
        start = str(c1["node_ids"][0] if str(c1["node_ids"][0]) != j_nid else c1["node_ids"][-1])
        goal = str(c2["node_ids"][-1] if str(c2["node_ids"][-1]) != j_nid else c2["node_ids"][0])
        path = dijkstra(self.adj, start, goal)
        self.assertIsNotNone(path, f"Expected route across junction {j_nid}")
        self.assertEqual(path[0], start)
        self.assertEqual(path[-1], goal)

    def test_reverse_route_on_twoway_corridor(self) -> None:
        """Dijkstra should route in reverse along a two-way corridor."""
        for c in self.corridors:
            if len(c["node_ids"]) < 5:
                continue
            s_node = str(c["node_ids"][-1])
            g_node = str(c["node_ids"][0])
            path = dijkstra(self.adj, s_node, g_node)
            if path is not None:
                self.assertEqual(path[0], s_node)
                self.assertEqual(path[-1], g_node)
                return
        self.fail("No two-way corridor found for reverse routing test")

    def test_unconnected_points_and_oneway_block(self) -> None:
        """Dijkstra must return None for unconnected components and reverse one-way edges."""
        # Find two disconnected nodes in graph or synthetic one-way
        fake_adj = {
            "A": [["B", 10.0, "c1", 60]],
            "B": [],
            "C": [["D", 10.0, "c2", 60]],
            "D": [["C", 10.0, "c2", 60]],
        }
        self.assertIsNone(dijkstra(fake_adj, "A", "C"))
        self.assertIsNone(dijkstra(fake_adj, "B", "A"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
