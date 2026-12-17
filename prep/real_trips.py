"""Parse real Brazil PVS 1 Hz GPS CSVs from dataset/ and inspect hard-braking events."""

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from prep.config import ROOT_DIR, load_config
from prep.validate_hotspots import cluster_hotspots, detect_hard_braking_events


def parse_pvs_csv(path: Path) -> dict[str, Any]:
    """Parse a PVS CSV (timestamp,latitude,longitude,accuracy,speed_meters_per_second)."""
    points: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ts_raw = float(row["timestamp"])
            lat = float(row["latitude"])
            lon = float(row["longitude"])
            acc = float(row.get("accuracy") or 0.0)
            spd_ms = float(row["speed_meters_per_second"])
            if not (math.isfinite(ts_raw) and math.isfinite(lat) and math.isfinite(lon) and math.isfinite(spd_ms)):
                continue
            ts_iso = datetime.fromtimestamp(ts_raw, tz=timezone.utc).isoformat()
            points.append(
                {
                    "timestamp": ts_iso,
                    "lat": round(lat, 6),
                    "lon": round(lon, 6),
                    "accuracy_m": round(acc, 1),
                    "speed_kmh": round(max(0.0, spd_ms * 3.6), 1),
                }
            )

    stem = path.stem
    return {
        "trip_id": f"real_{stem}",
        "vehicle_id": f"PVS-BR-{stem.upper()}",
        "label": f"Real Brazil PVS: {stem} ({len(points)} pts)",
        "source": "PVS Brazil (1 Hz GPS)",
        "simulated": False,
        "points": points,
    }


def main() -> None:
    cfg = load_config()
    dataset_dir = ROOT_DIR / "dataset"
    files = sorted(dataset_dir.glob("*.csv"))
    trips = [parse_pvs_csv(p) for p in files]

    # Filter out poor GPS accuracy (> 25 m) before braking detection
    filtered_trips = []
    for t in trips:
        good_pts = [p for p in t["points"] if p.get("accuracy_m", 0) <= 25.0]
        filtered_trips.append({**t, "points": good_pts})

    # Use centroid of first trip as local projection origin for Brazil braking check
    all_pts = [p for t in filtered_trips for p in t["points"]]
    origin = {
        "lat0": sum(p["lat"] for p in all_pts) / len(all_pts),
        "lon0": sum(p["lon"] for p in all_pts) / len(all_pts),
    }

    events = detect_hard_braking_events(filtered_trips, cfg, origin)
    hotspots = cluster_hotspots(events, cfg)

    out_path = ROOT_DIR / "web" / "data" / "real_trips.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"simulated": False, "source": "PVS Brazil", "trips": trips}, f)

    md_path = ROOT_DIR / "validation" / "real_braking_check.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Real Public Data Braking Check (PVS Brazil, 1 Hz GPS)",
        "",
        f"- Files processed: {len(trips)} ({', '.join(f.name for f in files)})",
        f"- Total GPS points: {sum(len(t['points']) for t in trips)}",
        f"- Hard-braking events detected (`>= {cfg['hard_braking_threshold_ms2']} m/s²`, `accuracy <= 25 m`, `speed >= 20 km/h`, `dt <= 2 s`): **{len(events)}**",
        f"- Clustered Unsafe hotspots (`>= {cfg['hotspot_min_vehicles']} vehicles` within {cfg['hotspot_radius_m']} m): **{len(hotspots)}**",
        "",
        "| # | Trip | Timestamp (UTC) | Lat, Lon | Entry → Exit (km/h) | Decel (m/s²) |",
        "|---|---|---|---|---|---:|",
    ]
    for idx, ev in enumerate(events, start=1):
        lines.append(
            f"| {idx} | `{ev['trip_id']}` | {ev['timestamp']} | `{ev['lat']}, {ev['lon']}` | "
            f"{ev['entry_speed_kmh']} → {ev['exit_speed_kmh']} | {ev['decel_ms2']} |"
        )
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(
        f"Exported {len(trips)} real Brazil trips ({sum(len(t['points']) for t in trips)} pts) -> "
        f"{len(events)} hard-braking events, {len(hotspots)} clustered hotspots."
    )


if __name__ == "__main__":
    main()
