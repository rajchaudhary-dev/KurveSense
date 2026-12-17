"""Detect bends on resampled road corridors, compute safe speeds, and export web JSON."""

import json
import math
import statistics
from pathlib import Path
from typing import Any

from prep.config import ROOT_DIR, load_config
from prep.fetch import get_osm_data
from prep.roads import extract_osm_features, resample_polyline, xy_to_latlon


def three_point_radius(
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
) -> float:
    """Compute circumradius through three (x, y) points. Returns math.inf if collinear."""
    a = math.hypot(p2[0] - p3[0], p2[1] - p3[1])
    b = math.hypot(p1[0] - p3[0], p1[1] - p3[1])
    c = math.hypot(p1[0] - p2[0], p1[1] - p2[1])
    area2 = abs((p2[0] - p1[0]) * (p3[1] - p1[1]) - (p2[1] - p1[1]) * (p3[0] - p1[0]))
    if area2 < 1e-6 or a < 1e-6 or b < 1e-6 or c < 1e-6:
        return math.inf
    return (a * b * c) / (2.0 * area2)


def fit_circle_least_squares(points: list[tuple[float, float]]) -> float:
    """Fit a circle via centered Kasa least-squares over all bend points; return radius."""
    n = len(points)
    if n < 3:
        return math.inf
    mx = sum(p[0] for p in points) / n
    my = sum(p[1] for p in points) / n

    suu = svv = suv = suuu = svvv = suvv = svuu = 0.0
    for x, y in points:
        u = x - mx
        v = y - my
        u2 = u * u
        v2 = v * v
        suu += u2
        svv += v2
        suv += u * v
        suuu += u2 * u
        svvv += v2 * v
        suvv += u * v2
        svuu += v * u2

    det = suu * svv - suv * suv
    if abs(det) < 1e-9:
        return math.inf

    rhs1 = 0.5 * (suuu + suvv)
    rhs2 = 0.5 * (svvv + svuu)
    uc = (rhs1 * svv - rhs2 * suv) / det
    vc = (suu * rhs2 - suv * rhs1) / det

    r2_mean = sum((x - mx - uc) ** 2 + (y - my - vc) ** 2 for x, y in points) / n
    return math.sqrt(r2_mean)


def median_smooth(values: list[float], window: int) -> list[float]:
    """Apply centered median filter of odd width `window`."""
    if window <= 1 or len(values) < 3:
        return list(values)
    half = window // 2
    out: list[float] = []
    n = len(values)
    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        out.append(statistics.median(values[lo:hi]))
    return out


def _signed_turn_deg(
    p_prev: tuple[float, float],
    p_curr: tuple[float, float],
    p_next: tuple[float, float],
) -> float:
    b1 = math.atan2(p_curr[1] - p_prev[1], p_curr[0] - p_prev[0])
    b2 = math.atan2(p_next[1] - p_curr[1], p_next[0] - p_curr[0])
    diff = math.degrees(b2 - b1)
    while diff > 180.0:
        diff -= 360.0
    while diff <= -180.0:
        diff += 360.0
    return diff


def safe_bend_speed_kmh(
    radius_m: float,
    e: float,
    f: float,
    cap_kmh: float,
) -> float:
    """Compute safe bend speed V = sqrt(127 * R * (e + f)), capped at road speed."""
    if not math.isfinite(radius_m) or radius_m <= 0:
        return round(cap_kmh, 1)
    v = math.sqrt(127.0 * radius_m * max(0.0, e + f))
    return round(min(v, cap_kmh), 1)


def detect_bends_on_samples(
    samples: list[dict[str, float]],
    cfg: dict[str, Any],
    corridor_meta: dict[str, Any] | None = None,
    origin: dict[str, float] | None = None,
    junction_dists: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Detect bend spans on a 10 m-resampled polyline and fit one least-squares circle per bend."""
    offset = int(cfg["circle_point_offset"])
    n = len(samples)
    if n < 2 * offset + 1:
        return []

    raw_radii = [math.inf] * n
    for i in range(offset, n - offset):
        p1 = (samples[i - offset]["x"], samples[i - offset]["y"])
        p2 = (samples[i]["x"], samples[i]["y"])
        p3 = (samples[i + offset]["x"], samples[i + offset]["y"])
        raw_radii[i] = three_point_radius(p1, p2, p3)

    smooth_radii = median_smooth(raw_radii, int(cfg["median_smoothing_window"]))

    max_r = float(cfg["bend_max_radius_m"])
    min_deflection = float(cfg["bend_min_deflection_deg"])
    max_node_spacing = float(cfg["low_confidence_node_spacing_m"])
    single_v_share = float(cfg["low_confidence_single_vertex_share"])
    single_v_min_deg = float(cfg["low_confidence_single_vertex_min_deg"])
    bridge_gap = int(cfg.get("bend_span_bridge_gap_samples", 2))

    # Group contiguous samples with smoothed radius < max_r, bridging tiny noise gaps
    is_bend = [r < max_r for r in smooth_radii]
    if bridge_gap > 0:
        for i in range(n):
            if not is_bend[i]:
                left_ok = any(is_bend[j] for j in range(max(0, i - bridge_gap), i))
                right_ok = any(is_bend[j] for j in range(i + 1, min(n, i + bridge_gap + 1)))
                if left_ok and right_ok:
                    is_bend[i] = True

    spans: list[tuple[int, int]] = []
    in_span = False
    start = 0
    for i, flag in enumerate(is_bend):
        if flag and not in_span:
            in_span = True
            start = i
        elif not flag and in_span:
            in_span = False
            spans.append((start, i - 1))
    if in_span:
        spans.append((start, n - 1))

    meta = corridor_meta or {}
    if meta.get("maxspeed_kmh") is not None:
        cap_kmh = float(meta["maxspeed_kmh"])
        speed_source = "osm_maxspeed"
    else:
        cap_kmh = float(meta.get("assumed_desired_speed_kmh", 60.0))
        speed_source = "assumed_desired_speed"

    e = float(cfg["superelevation_e"])
    f_dry = float(cfg["bend_friction_f"]["dry"])
    f_wet = float(cfg["bend_friction_f"]["wet"])

    bends: list[dict[str, Any]] = []
    for s_idx, e_idx in spans:
        # Compute total signed deflection across the bend span
        signed_sum = 0.0
        for k in range(max(1, s_idx), min(n - 1, e_idx + 1)):
            p_prev = (samples[k - 1]["x"], samples[k - 1]["y"])
            p_curr = (samples[k]["x"], samples[k]["y"])
            p_next = (samples[k + 1]["x"], samples[k + 1]["y"])
            signed_sum += _signed_turn_deg(p_prev, p_curr, p_next)

        deflection_deg = abs(signed_sum)
        if deflection_deg < min_deflection:
            continue

        span_pts = [(samples[k]["x"], samples[k]["y"]) for k in range(s_idx, e_idx + 1)]
        rep_r = fit_circle_least_squares(span_pts)
        if not math.isfinite(rep_r) or rep_r >= max_r:
            continue
        apex_idx = (s_idx + e_idx) // 2

        # Low-confidence checks (Requirement 4)
        max_orig_seg = max(samples[k]["orig_seg_len_m"] for k in range(s_idx, e_idx + 1))
        max_orig_vertex = max(samples[k]["nearest_orig_vertex_deg"] for k in range(s_idx, e_idx + 1))

        # Suppress turns concentrated at a >=3-arm junction node
        j_suppress_r = float(cfg.get("junction_turn_suppress_radius_m", 30.0))
        s_dist = samples[s_idx]["dist_m"]
        e_dist = samples[e_idx]["dist_m"]
        a_dist = samples[apex_idx]["dist_m"]
        if junction_dists:
            at_junction = any(
                (s_dist - j_suppress_r <= j["dist_m"] <= e_dist + j_suppress_r)
                and (
                    (max_orig_vertex >= single_v_min_deg and max_orig_vertex >= 0.55 * deflection_deg)
                    or abs(a_dist - j["dist_m"]) <= j_suppress_r
                )
                for j in junction_dists
            )
            if at_junction:
                continue

        reasons: list[str] = []
        if max_orig_seg > max_node_spacing:
            reasons.append(f"sparse_osm_nodes>{int(max_node_spacing)}m")
        if max_orig_vertex >= single_v_min_deg and max_orig_vertex >= single_v_share * deflection_deg:
            reasons.append("single_sharp_vertex")

        if origin:
            apex_lat, apex_lon = xy_to_latlon(
                samples[apex_idx]["x"], samples[apex_idx]["y"], origin["lat0"], origin["lon0"]
            )
            start_lat, start_lon = xy_to_latlon(
                samples[s_idx]["x"], samples[s_idx]["y"], origin["lat0"], origin["lon0"]
            )
            end_lat, end_lon = xy_to_latlon(
                samples[e_idx]["x"], samples[e_idx]["y"], origin["lat0"], origin["lon0"]
            )
        else:
            apex_lat = apex_lon = start_lat = start_lon = end_lat = end_lon = 0.0

        bends.append(
            {
                "corridor_id": meta.get("corridor_id", "synthetic"),
                "highway": meta.get("highway", "unknown"),
                "name": meta.get("name", ""),
                "ref": meta.get("ref", ""),
                "direction": "left" if signed_sum > 0 else "right",
                "radius_m": round(rep_r, 1),
                "deflection_deg": round(deflection_deg, 1),
                "length_m": round(samples[e_idx]["dist_m"] - samples[s_idx]["dist_m"], 1),
                "start_dist_m": round(samples[s_idx]["dist_m"], 1),
                "end_dist_m": round(samples[e_idx]["dist_m"], 1),
                "apex_dist_m": round(samples[apex_idx]["dist_m"], 1),
                "apex_lat": round(apex_lat, 6),
                "apex_lon": round(apex_lon, 6),
                "start_lat": round(start_lat, 6),
                "start_lon": round(start_lon, 6),
                "end_lat": round(end_lat, 6),
                "end_lon": round(end_lon, 6),
                "safe_speed_dry_kmh": safe_bend_speed_kmh(rep_r, e, f_dry, cap_kmh),
                "safe_speed_wet_kmh": safe_bend_speed_kmh(rep_r, e, f_wet, cap_kmh),
                "road_speed_cap_kmh": cap_kmh,
                "speed_source": speed_source,
                "confidence": "low" if reasons else "normal",
                "low_confidence_reasons": reasons,
                "max_orig_node_spacing_m": round(max_orig_seg, 1),
            }
        )

    return bends


def run_pipeline(refresh: bool = False) -> dict[str, Any]:
    """Run full M1 preparation pipeline and write web/data/*.json."""
    cfg = load_config()
    raw = get_osm_data(cfg, refresh=refresh)
    features = extract_osm_features(raw, cfg)
    origin = features["origin"]
    nodes_xy = features["nodes_xy"]
    nodes_latlon = features["nodes_latlon"]
    step_m = float(cfg["resample_step_m"])

    all_bends: list[dict[str, Any]] = []
    all_junctions: list[dict[str, Any]] = []
    exported_corridors: list[dict[str, Any]] = []
    node_arms = features.get("node_arms", {})
    way_to_corr: dict[int, tuple[str, float]] = {}

    for corr in features["corridors"]:
        cap_kmh = float(corr["maxspeed_kmh"] or corr["assumed_desired_speed_kmh"])
        for wid in corr["way_ids"]:
            way_to_corr[wid] = (corr["corridor_id"], cap_kmh)
        coords_xy = [nodes_xy[nid] for nid in corr["node_ids"]]
        cum_d = [0.0]
        for i in range(len(coords_xy) - 1):
            cum_d.append(
                cum_d[-1] + math.hypot(coords_xy[i + 1][0] - coords_xy[i][0], coords_xy[i + 1][1] - coords_xy[i][1])
            )
        corr_juncs: list[dict[str, Any]] = []
        for i, nid in enumerate(corr["node_ids"]):
            arms = node_arms.get(nid, 0)
            if arms >= 3:
                lat, lon = nodes_latlon[nid]
                corr_juncs.append(
                    {
                        "corridor_id": corr["corridor_id"],
                        "node_id": nid,
                        "dist_m": round(cum_d[i], 1),
                        "arms": arms,
                        "lat": round(lat, 6),
                        "lon": round(lon, 6),
                    }
                )

        samples = resample_polyline(coords_xy, step_m=step_m)
        bends = detect_bends_on_samples(
            samples, cfg, corridor_meta=corr, origin=origin, junction_dists=corr_juncs
        )
        for idx, b in enumerate(bends):
            b["bend_id"] = f"{corr['corridor_id']}_b{idx + 1}"
            all_bends.append(b)

        for j in corr_juncs:
            j["on_bend"] = any(
                b["start_dist_m"] - 20.0 <= j["dist_m"] <= b["end_dist_m"] + 20.0 for b in bends
            )
            all_junctions.append(j)

        exported_corridors.append(
            {
                "corridor_id": corr["corridor_id"],
                "way_ids": corr["way_ids"],
                "node_ids": corr["node_ids"],
                "highway": corr["highway"],
                "name": corr["name"],
                "ref": corr["ref"],
                "maxspeed_kmh": corr["maxspeed_kmh"],
                "assumed_desired_speed_kmh": corr["assumed_desired_speed_kmh"],
                "coords": [
                    [round(nodes_latlon[nid][0], 6), round(nodes_latlon[nid][1], 6)]
                    for nid in corr["node_ids"]
                ],
                "length_m": round(samples[-1]["dist_m"], 1) if samples else 0.0,
            }
        )

    out_dir = ROOT_DIR / "web" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Build one-way-aware routing graph over shared OSM node IDs
    graph_nodes: dict[str, list[float]] = {}
    graph_adj: dict[str, list[list[Any]]] = {}
    for w in features.get("main_ways", []):
        nids = [n for n in w.get("nodes", []) if n in nodes_xy]
        if len(nids) < 2:
            continue
        cid, cap_kmh = way_to_corr.get(w["way_id"], (f"w_{w['way_id']}", float(w["assumed_desired_speed_kmh"])))
        ow = w.get("oneway", 0)
        for i in range(len(nids) - 1):
            u, v = nids[i], nids[i + 1]
            d = round(math.hypot(nodes_xy[v][0] - nodes_xy[u][0], nodes_xy[v][1] - nodes_xy[u][1]), 2)
            su, sv = str(u), str(v)
            graph_nodes[su] = [round(nodes_latlon[u][0], 6), round(nodes_latlon[u][1], 6)]
            graph_nodes[sv] = [round(nodes_latlon[v][0], 6), round(nodes_latlon[v][1], 6)]
            if ow in (0, 1):
                graph_adj.setdefault(su, []).append([sv, d, cid, cap_kmh])
            if ow in (0, -1):
                graph_adj.setdefault(sv, []).append([su, d, cid, cap_kmh])

    with open(out_dir / "roads.json", "w", encoding="utf-8") as f:
        json.dump({"origin": origin, "corridors": exported_corridors}, f)
    with open(out_dir / "bends.json", "w", encoding="utf-8") as f:
        json.dump({"bends": all_bends}, f, indent=2)
    with open(out_dir / "junctions.json", "w", encoding="utf-8") as f:
        json.dump({"junctions": all_junctions}, f)
    with open(out_dir / "graph.json", "w", encoding="utf-8") as f:
        json.dump({"nodes": graph_nodes, "adj": graph_adj}, f)
    with open(out_dir / "side_roads.json", "w", encoding="utf-8") as f:
        json.dump({"side_roads": features["side_roads"]}, f)
    with open(out_dir / "context.json", "w", encoding="utf-8") as f:
        json.dump(
            {"schools": features["schools"], "villages": features["villages"]},
            f,
            indent=2,
        )

    return {
        "corridors": len(exported_corridors),
        "bends": len(all_bends),
        "junctions": len(all_junctions),
        "side_roads": len(features["side_roads"]),
        "schools": len(features["schools"]),
        "villages": len(features["villages"]),
    }


def main() -> None:
    summary = run_pipeline()
    print(
        f"Prepared {summary['corridors']} corridors, {summary['bends']} bends, "
        f"{summary['junctions']} junctions, {summary['side_roads']} side roads, "
        f"{summary['schools']} schools, {summary['villages']} villages."
    )


if __name__ == "__main__":
    main()
