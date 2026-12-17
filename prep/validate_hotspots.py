"""Hard-braking detector, hotspot clustering, and simulation accuracy measurement."""

import json
import math
from datetime import datetime
from typing import Any

from prep.config import ROOT_DIR, load_config
from prep.roads import latlon_to_xy


def _bearing_deg(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    b = math.degrees(math.atan2(p2[0] - p1[0], p2[1] - p1[1]))
    return (b + 360.0) % 360.0


def _angle_diff_deg(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return 360.0 - d if d > 180.0 else d


def detect_hard_braking_events(
    trips: list[dict[str, Any]],
    cfg: dict[str, Any],
    origin: dict[str, float],
) -> list[dict[str, Any]]:
    """Detect hard-braking events (>= 3 m/s^2) ignoring dt > 2s, speed < 20 km/h, and jumps."""
    thresh = float(cfg["hard_braking_threshold_ms2"])
    max_impossible = 12.0  # m/s^2 physical upper bound to reject GPS speed spikes
    events: list[dict[str, Any]] = []

    for trip in trips:
        pts = trip.get("points", [])
        vid = trip.get("vehicle_id", trip.get("trip_id", "unknown"))
        tid = trip.get("trip_id", "unknown")
        for i in range(1, len(pts)):
            p0, p1 = pts[i - 1], pts[i]
            t0 = datetime.fromisoformat(p0["timestamp"]).timestamp()
            t1 = datetime.fromisoformat(p1["timestamp"]).timestamp()
            dt = t1 - t0
            if dt <= 0 or dt > 2.0:
                continue
            v0_kmh = float(p0["speed_kmh"])
            v1_kmh = float(p1["speed_kmh"])
            if v0_kmh < 20.0:
                continue
            decel = (v0_kmh - v1_kmh) / 3.6 / dt
            if decel < thresh or decel > max_impossible:
                continue

            xy0 = latlon_to_xy(p0["lat"], p0["lon"], origin["lat0"], origin["lon0"])
            xy1 = latlon_to_xy(p1["lat"], p1["lon"], origin["lat0"], origin["lon0"])
            hdg = _bearing_deg(xy0, xy1)
            events.append(
                {
                    "trip_id": tid,
                    "vehicle_id": vid,
                    "timestamp": p1["timestamp"],
                    "epoch_s": t1,
                    "lat": p1["lat"],
                    "lon": p1["lon"],
                    "x": xy1[0],
                    "y": xy1[1],
                    "heading_deg": round(hdg, 1),
                    "entry_speed_kmh": v0_kmh,
                    "exit_speed_kmh": v1_kmh,
                    "decel_ms2": round(decel, 2),
                    "simulated": bool(trip.get("simulated", False)),
                }
            )
    return events


def cluster_hotspots(
    events: list[dict[str, Any]],
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    """Cluster events within 50 m, same direction (<=45 deg), 30 days; flag if >=3 vehicles."""
    radius_m = float(cfg["hotspot_radius_m"])
    window_s = float(cfg["hotspot_window_days"]) * 86400.0
    min_veh = int(cfg["hotspot_min_vehicles"])

    used = [False] * len(events)
    clusters: list[dict[str, Any]] = []

    for i, seed in enumerate(events):
        if used[i]:
            continue
        group = [seed]
        used[i] = True
        for j in range(i + 1, len(events)):
            if used[j]:
                continue
            ev = events[j]
            if abs(ev["epoch_s"] - seed["epoch_s"]) > window_s:
                continue
            if _angle_diff_deg(ev["heading_deg"], seed["heading_deg"]) > 45.0:
                continue
            if math.hypot(ev["x"] - seed["x"], ev["y"] - seed["y"]) <= radius_m:
                group.append(ev)
                used[j] = True

        vehicles = sorted({g["vehicle_id"] for g in group})
        if len(vehicles) >= min_veh:
            dates = sorted(g["timestamp"][:10] for g in group)
            clusters.append(
                {
                    "lat": round(sum(g["lat"] for g in group) / len(group), 6),
                    "lon": round(sum(g["lon"] for g in group) / len(group), 6),
                    "x": sum(g["x"] for g in group) / len(group),
                    "y": sum(g["y"] for g in group) / len(group),
                    "heading_deg": round(seed["heading_deg"], 1),
                    "event_count": len(group),
                    "vehicle_count": len(vehicles),
                    "date_start": dates[0],
                    "date_end": dates[-1],
                    "min_entry_kmh": round(min(g["entry_speed_kmh"] for g in group), 1),
                    "max_entry_kmh": round(max(g["entry_speed_kmh"] for g in group), 1),
                    "max_decel_ms2": round(max(g["decel_ms2"] for g in group), 2),
                }
            )
    return clusters


def evaluate_fleet_accuracy() -> dict[str, Any]:
    """Measure simulation accuracy of the detector against injected fleet hotspots."""
    cfg = load_config()
    out_dir = ROOT_DIR / "web" / "data"
    with open(out_dir / "roads.json", "r", encoding="utf-8") as f:
        origin = json.load(f)["origin"]
    with open(out_dir / "fleet_trips.json", "r", encoding="utf-8") as f:
        fleet = json.load(f)

    events = detect_hard_braking_events(fleet["trips"], cfg, origin)
    hotspots = cluster_hotspots(events, cfg)

    injected = fleet["injected_hotspots"]
    matched_inj = set()
    matched_hs = set()
    for hi, hs in enumerate(hotspots):
        for ii, inj in enumerate(injected):
            ix, iy = latlon_to_xy(inj["lat"], inj["lon"], origin["lat0"], origin["lon0"])
            ax, ay = latlon_to_xy(inj["apex_lat"], inj["apex_lon"], origin["lat0"], origin["lon0"])
            if min(math.hypot(hs["x"] - ix, hs["y"] - iy), math.hypot(hs["x"] - ax, hs["y"] - ay)) <= 120.0:
                matched_inj.add(ii)
                matched_hs.add(hi)

    tp = len(matched_inj)
    fn = len(injected) - tp
    fp = len(hotspots) - len(matched_hs)
    precision = tp / len(hotspots) if hotspots else 0.0
    recall = tp / len(injected) if injected else 0.0

    summary = {
        "label": "Simulation accuracy (1 Hz GPS noise, not real-world accuracy)",
        "vehicles": fleet["vehicle_count"],
        "trips": len(fleet["trips"]),
        "hard_braking_events": len(events),
        "injected_sites": len(injected),
        "flagged_hotspots": len(hotspots),
        "true_positives": tp,
        "false_negatives": fn,
        "false_positives": fp,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
    }

    with open(out_dir / "fleet_validation.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    md_path = ROOT_DIR / "validation" / "hotspots_accuracy.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(
            f"# Hotspot Detector Simulation Accuracy\n\n"
            f"**Note:** This is **simulation accuracy** on 1 Hz noisy synthetic GPS trips, **not** real-world accuracy.\n\n"
            f"- Fleet: {summary['vehicles']} vehicles, {summary['trips']} trips over {fleet['window_days']} days\n"
            f"- Hard braking events detected (`>= {cfg['hard_braking_threshold_ms2']} m/s²`): {summary['hard_braking_events']}\n"
            f"- Injected known hotspots: {summary['injected_sites']}\n"
            f"- Flagged hotspots (`>= {cfg['hotspot_min_vehicles']} vehicles` within {cfg['hotspot_radius_m']} m): {summary['flagged_hotspots']}\n"
            f"- True positives (known sites found): **{tp} / {len(injected)}** (Recall: {recall:.1%})\n"
            f"- False positives (false flags): **{fp}** (Precision: {precision:.1%})\n"
        )
    return summary


if __name__ == "__main__":
    res = evaluate_fleet_accuracy()
    print(res)
