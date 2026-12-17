"""Parse OSM elements, join ways into continuous corridors, and resample geometry."""

import math
import re
from typing import Any

EARTH_RADIUS_M = 6_371_000.0


def parse_maxspeed(raw: str | None) -> float | None:
    """Parse an OSM maxspeed tag into km/h, or return None if absent/unparseable."""
    if not raw:
        return None
    text = raw.strip().lower()
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(mph|km/h|kmh|kph)?$", text)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "mph":
        return round(val * 1.60934, 1)
    return val


def latlon_to_xy(lat: float, lon: float, lat0: float, lon0: float) -> tuple[float, float]:
    """Project WGS84 lat/lon to local tangent-plane meters around (lat0, lon0)."""
    cos_lat0 = math.cos(math.radians(lat0))
    x = EARTH_RADIUS_M * math.radians(lon - lon0) * cos_lat0
    y = EARTH_RADIUS_M * math.radians(lat - lat0)
    return x, y


def xy_to_latlon(x: float, y: float, lat0: float, lon0: float) -> tuple[float, float]:
    """Inverse-project local tangent-plane meters back to WGS84 lat/lon."""
    cos_lat0 = math.cos(math.radians(lat0))
    lat = lat0 + math.degrees(y / EARTH_RADIUS_M)
    lon = lon0 + math.degrees(x / (EARTH_RADIUS_M * cos_lat0))
    return lat, lon


def _bearing_rad(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    return math.atan2(p2[1] - p1[1], p2[0] - p1[0])


def _angle_diff_deg(b1: float, b2: float) -> float:
    diff = math.degrees(b2 - b1)
    while diff > 180.0:
        diff -= 360.0
    while diff <= -180.0:
        diff += 360.0
    return abs(diff)


def _way_turn_angle(
    prev_xy: list[tuple[float, float]],
    cand_xy: list[tuple[float, float]],
) -> float:
    """Compute deflection angle (deg) from end of prev_xy into start of cand_xy."""
    b_in = _bearing_rad(prev_xy[-2], prev_xy[-1])
    b_out = _bearing_rad(cand_xy[0], cand_xy[1])
    return _angle_diff_deg(b_in, b_out)


def join_ways_into_corridors(
    ways: list[dict[str, Any]],
    nodes_xy: dict[int, tuple[float, float]],
    max_join_turn_deg: float = 110.0,
) -> list[dict[str, Any]]:
    """Join OSM ways into continuous corridors by same ref/name, else straightest continuation."""
    valid_ways: list[dict[str, Any]] = []
    for w in ways:
        nids = [nid for nid in w.get("nodes", []) if nid in nodes_xy]
        if len(nids) >= 2:
            item = dict(w)
            item["nodes"] = nids
            valid_ways.append(item)

    # Map endpoint node_id -> list of way indices
    endpoint_map: dict[int, list[int]] = {}
    for idx, w in enumerate(valid_ways):
        nids = w["nodes"]
        endpoint_map.setdefault(nids[0], []).append(idx)
        if nids[-1] != nids[0]:
            endpoint_map.setdefault(nids[-1], []).append(idx)

    used: set[int] = set()
    corridors: list[dict[str, Any]] = []

    def pick_best_next(
        curr_end_nid: int,
        curr_xy: list[tuple[float, float]],
        curr_ref: str,
        curr_name: str,
    ) -> tuple[int, bool] | None:
        """Return (way_idx, should_reverse) for best continuation at curr_end_nid."""
        candidates: list[tuple[int, float, int, bool]] = []
        for w_idx in endpoint_map.get(curr_end_nid, []):
            if w_idx in used:
                continue
            cand = valid_ways[w_idx]
            nids = cand["nodes"]
            if nids[0] == curr_end_nid:
                rev = False
                cand_xy = [nodes_xy[n] for n in nids]
            elif nids[-1] == curr_end_nid:
                rev = True
                cand_xy = [nodes_xy[n] for n in reversed(nids)]
            else:
                continue

            turn = _way_turn_angle(curr_xy, cand_xy)
            if turn > max_join_turn_deg:
                continue

            cand_ref = (cand.get("ref") or "").strip().lower()
            cand_name = (cand.get("name") or "").strip().lower()
            same_identity = (
                (bool(curr_ref) and cand_ref == curr_ref)
                or (bool(curr_name) and cand_name == curr_name)
            )
            priority = 0 if same_identity else 1
            candidates.append((priority, turn, w_idx, rev))

        if not candidates:
            return None
        candidates.sort(key=lambda t: (t[0], t[1]))
        _, _, best_idx, best_rev = candidates[0]
        return best_idx, best_rev

    # Prefer starting from dead-end / degree-1 endpoints so corridors aren't split in the middle
    start_order = sorted(
        range(len(valid_ways)),
        key=lambda i: min(
            len(endpoint_map.get(valid_ways[i]["nodes"][0], [])),
            len(endpoint_map.get(valid_ways[i]["nodes"][-1], [])),
        ),
    )

    for seed_idx in start_order:
        if seed_idx in used:
            continue
        used.add(seed_idx)
        seed = valid_ways[seed_idx]
        corr_nids = list(seed["nodes"])
        corr_ways = [seed]
        curr_ref = (seed.get("ref") or "").strip().lower()
        curr_name = (seed.get("name") or "").strip().lower()

        # Extend forward from end
        while True:
            curr_xy = [nodes_xy[n] for n in corr_nids[-2:]]
            nxt = pick_best_next(corr_nids[-1], curr_xy, curr_ref, curr_name)
            if nxt is None:
                break
            w_idx, rev = nxt
            used.add(w_idx)
            w = valid_ways[w_idx]
            corr_ways.append(w)
            added = list(reversed(w["nodes"])) if rev else list(w["nodes"])
            corr_nids.extend(added[1:])
            if not curr_ref and w.get("ref"):
                curr_ref = w["ref"].strip().lower()
            if not curr_name and w.get("name"):
                curr_name = w["name"].strip().lower()

        # Extend backward from start
        while True:
            curr_xy = [nodes_xy[corr_nids[1]], nodes_xy[corr_nids[0]]]
            nxt = pick_best_next(corr_nids[0], curr_xy, curr_ref, curr_name)
            if nxt is None:
                break
            w_idx, rev = nxt
            used.add(w_idx)
            w = valid_ways[w_idx]
            corr_ways.insert(0, w)
            # cand_xy starts at corr_nids[0], so to prepend we reverse it
            added = list(reversed(w["nodes"])) if rev else list(w["nodes"])
            corr_nids = list(reversed(added[1:])) + corr_nids

        # Pick representative metadata from constituent ways
        highway = seed["highway"]
        name = next((w["name"] for w in corr_ways if w.get("name")), "")
        ref = next((w["ref"] for w in corr_ways if w.get("ref")), "")
        maxspeeds = [w["maxspeed_kmh"] for w in corr_ways if w.get("maxspeed_kmh") is not None]
        maxspeed_kmh = min(maxspeeds) if maxspeeds else None
        desired_speed = min(w["assumed_desired_speed_kmh"] for w in corr_ways)

        corridors.append(
            {
                "corridor_id": f"c_{seed['way_id']}",
                "way_ids": [w["way_id"] for w in corr_ways],
                "node_ids": corr_nids,
                "highway": highway,
                "name": name,
                "ref": ref,
                "maxspeed_kmh": maxspeed_kmh,
                "assumed_desired_speed_kmh": desired_speed,
            }
        )

    return corridors


def resample_polyline(
    coords_xy: list[tuple[float, float]],
    step_m: float = 10.0,
) -> list[dict[str, float]]:
    """Resample an (x, y) polyline at uniform step_m intervals, tracking original node spacing and vertex turns."""
    if len(coords_xy) < 2:
        return []

    # Precompute cumulative distances, segment lengths, and vertex turn angles on original polyline
    cum_dist = [0.0]
    seg_lens: list[float] = []
    for i in range(len(coords_xy) - 1):
        dx = coords_xy[i + 1][0] - coords_xy[i][0]
        dy = coords_xy[i + 1][1] - coords_xy[i][1]
        d = math.hypot(dx, dy)
        seg_lens.append(d)
        cum_dist.append(cum_dist[-1] + d)

    total_len = cum_dist[-1]
    if total_len < step_m:
        return []

    vertex_turns = [0.0] * len(coords_xy)
    for i in range(1, len(coords_xy) - 1):
        if seg_lens[i - 1] > 0.1 and seg_lens[i] > 0.1:
            b1 = _bearing_rad(coords_xy[i - 1], coords_xy[i])
            b2 = _bearing_rad(coords_xy[i], coords_xy[i + 1])
            vertex_turns[i] = _angle_diff_deg(b1, b2)

    samples: list[dict[str, float]] = []
    seg_idx = 0
    s = 0.0
    while s <= total_len + 1e-6:
        while seg_idx < len(seg_lens) - 1 and cum_dist[seg_idx + 1] < s:
            seg_idx += 1
        seg_len = seg_lens[seg_idx]
        if seg_len <= 1e-9:
            t = 0.0
        else:
            t = max(0.0, min(1.0, (s - cum_dist[seg_idx]) / seg_len))
        x = coords_xy[seg_idx][0] + t * (coords_xy[seg_idx + 1][0] - coords_xy[seg_idx][0])
        y = coords_xy[seg_idx][1] + t * (coords_xy[seg_idx + 1][1] - coords_xy[seg_idx][1])

        # Nearest original vertex turn within +/- step_m
        d_start = abs(s - cum_dist[seg_idx])
        d_end = abs(cum_dist[seg_idx + 1] - s)
        nearest_turn = 0.0
        if d_start <= step_m and d_start <= d_end:
            nearest_turn = vertex_turns[seg_idx]
        elif d_end <= step_m:
            nearest_turn = vertex_turns[seg_idx + 1]

        samples.append(
            {
                "x": x,
                "y": y,
                "dist_m": s,
                "orig_seg_len_m": seg_len,
                "nearest_orig_vertex_deg": nearest_turn,
            }
        )
        s += step_m

    return samples


def extract_osm_features(
    raw: dict[str, Any],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Parse raw Overpass JSON into corridors, side roads, schools, and villages."""
    elements = raw.get("elements", [])
    nodes_latlon: dict[int, tuple[float, float]] = {}
    schools: list[dict[str, Any]] = []
    villages: list[dict[str, Any]] = []
    raw_ways: list[dict[str, Any]] = []

    for el in elements:
        etype = el.get("type")
        tags = el.get("tags", {})
        if etype == "node":
            nid = el["id"]
            lat, lon = float(el["lat"]), float(el["lon"])
            nodes_latlon[nid] = (lat, lon)
            if tags.get("amenity") == "school":
                schools.append({"id": nid, "name": tags.get("name", ""), "lat": lat, "lon": lon})
            if tags.get("place") in ("village", "town", "hamlet"):
                villages.append(
                    {
                        "id": nid,
                        "name": tags.get("name", ""),
                        "place": tags["place"],
                        "lat": lat,
                        "lon": lon,
                    }
                )
        elif etype == "way":
            raw_ways.append(el)

    if not nodes_latlon:
        raise ValueError("No nodes found in OSM data.")

    lat0 = sum(p[0] for p in nodes_latlon.values()) / len(nodes_latlon)
    lon0 = sum(p[1] for p in nodes_latlon.values()) / len(nodes_latlon)
    nodes_xy = {
        nid: latlon_to_xy(lat, lon, lat0, lon0) for nid, (lat, lon) in nodes_latlon.items()
    }

    main_classes = set(cfg["main_road_classes"])
    side_classes = set(cfg["side_road_classes"])
    desired_speeds = cfg["assumed_desired_speeds_kmh"]

    main_ways: list[dict[str, Any]] = []
    side_roads: list[dict[str, Any]] = []
    node_arms: dict[int, int] = {}

    def _count_way_arms(nids: list[int]) -> None:
        m = len(nids)
        for idx, nid in enumerate(nids):
            # Endpoint adds 1 arm; interior pass-through node adds 2 arms
            node_arms[nid] = node_arms.get(nid, 0) + (1 if (idx == 0 or idx == m - 1) else 2)

    for w in raw_ways:
        tags = w.get("tags", {})
        if tags.get("amenity") == "school":
            pts = [nodes_latlon[n] for n in w.get("nodes", []) if n in nodes_latlon]
            if pts:
                schools.append(
                    {
                        "id": w["id"],
                        "name": tags.get("name", ""),
                        "lat": sum(p[0] for p in pts) / len(pts),
                        "lon": sum(p[1] for p in pts) / len(pts),
                    }
                )
            continue

        hw = tags.get("highway")
        if hw in main_classes:
            nids = [n for n in w.get("nodes", []) if n in nodes_latlon]
            if len(nids) >= 2:
                _count_way_arms(nids)
            ow = (tags.get("oneway") or "").strip().lower()
            if ow in ("yes", "true", "1") or tags.get("junction") == "roundabout":
                oneway_dir = 1
            elif ow == "-1":
                oneway_dir = -1
            else:
                oneway_dir = 0
            main_ways.append(
                {
                    "way_id": w["id"],
                    "nodes": w.get("nodes", []),
                    "highway": hw,
                    "name": tags.get("name", ""),
                    "ref": tags.get("ref", ""),
                    "oneway": oneway_dir,
                    "maxspeed_kmh": parse_maxspeed(tags.get("maxspeed")),
                    "assumed_desired_speed_kmh": desired_speeds[hw],
                }
            )
        elif hw in side_classes:
            nids = [n for n in w.get("nodes", []) if n in nodes_latlon]
            if len(nids) >= 2:
                _count_way_arms(nids)
                side_roads.append(
                    {
                        "way_id": w["id"],
                        "highway": hw,
                        "name": tags.get("name", ""),
                        "node_ids": nids,
                        "coords": [[nodes_latlon[n][0], nodes_latlon[n][1]] for n in nids],
                    }
                )

    corridors = join_ways_into_corridors(main_ways, nodes_xy)
    return {
        "origin": {"lat0": lat0, "lon0": lon0},
        "nodes_latlon": nodes_latlon,
        "nodes_xy": nodes_xy,
        "node_arms": node_arms,
        "main_ways": main_ways,
        "corridors": corridors,
        "side_roads": side_roads,
        "schools": schools,
        "villages": villages,
    }
