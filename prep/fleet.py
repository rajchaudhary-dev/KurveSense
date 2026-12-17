"""Simulate a 30+ vehicle, 30-day fleet on Ambedkar Nagar corridors with fixed hotspot sites."""

import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from prep.config import ROOT_DIR, load_config
from prep.simulate import simulate_trip_on_corridor


def generate_fleet_trips(n_vehicles: int = 35, days: int = 30) -> dict[str, Any]:
    """Generate a 30-day fleet with fixed known late-braking hotspots."""
    cfg = load_config()
    rng = random.Random(int(cfg["simulator"]["seed"]))

    out_dir = ROOT_DIR / "web" / "data"
    with open(out_dir / "roads.json", "r", encoding="utf-8") as f:
        roads = json.load(f)
    with open(out_dir / "bends.json", "r", encoding="utf-8") as f:
        bends = json.load(f)

    origin = roads["origin"]
    corridors = {c["corridor_id"]: c for c in roads["corridors"]}
    bends_by_corr: dict[str, list[dict[str, Any]]] = {}
    for b in bends["bends"]:
        bends_by_corr.setdefault(b["corridor_id"], []).append(b)

    # Pick top 3 corridors with speed-reducing bends for the fleet routes
    cids = sorted(
        [
            cid for cid, bs in bends_by_corr.items()
            if corridors[cid]["length_m"] >= 1000
            and any(b["safe_speed_dry_kmh"] < b["road_speed_cap_kmh"] - 8 for b in bs)
        ],
        key=lambda c: sum(1 for b in bends_by_corr[c] if b["safe_speed_dry_kmh"] < b["road_speed_cap_kmh"] - 8),
        reverse=True,
    )[:3]

    # Select 4 fixed known hotspot bends (first 2 on corridor 0, 1 on corridor 1, 1 on corridor 2)
    injected_hotspots: list[dict[str, Any]] = []
    for idx, cid in enumerate(cids):
        candidates = [
            b for b in bends_by_corr[cid]
            if b["safe_speed_dry_kmh"] < b["road_speed_cap_kmh"] - 8
        ]
        take = 2 if idx == 0 else 1
        for b in candidates[:take]:
            injected_hotspots.append(
                {
                    "bend_id": b["bend_id"],
                    "corridor_id": cid,
                    "lat": b["start_lat"],
                    "lon": b["start_lon"],
                    "apex_lat": b["apex_lat"],
                    "apex_lon": b["apex_lon"],
                    "safe_speed_dry_kmh": b["safe_speed_dry_kmh"],
                }
            )
    injected_ids = {h["bend_id"] for h in injected_hotspots}

    base_time = datetime(2026, 11, 17, 6, 0, 0, tzinfo=timezone.utc)
    mix = cfg["simulator"]["rider_mix"]
    trips: list[dict[str, Any]] = []

    # 35 vehicles over 30 days (~2 trips per vehicle across the month = ~70 trips)
    for v_idx in range(n_vehicles):
        veh_id = f"SIM-FLT-{v_idx + 1:02d}"
        # Assign rider type deterministically by mix (70% normal, 20% late_braker, 10% overspeeder)
        r_val = v_idx / n_vehicles
        if r_val < mix["normal"]:
            rider = "normal"
        elif r_val < mix["normal"] + mix["late_braker"]:
            rider = "late_braker"
        else:
            rider = "overspeeder"

        # Each vehicle makes 2 trips on different days
        for t_num in range(2):
            cid = cids[(v_idx + t_num) % len(cids)]
            corr = corridors[cid]
            cbends = bends_by_corr[cid]
            day_offset = (v_idx * 3 + t_num * 11) % days
            hour_offset = (v_idx * 2 + t_num * 5) % 14
            t_start = base_time + timedelta(days=day_offset, hours=hour_offset)

            trip = simulate_trip_on_corridor(
                corr=corr,
                cbends=cbends,
                origin=origin,
                rider_type=rider,
                trip_id=f"flt_{veh_id}_{t_num + 1}",
                vehicle_id=veh_id,
                cfg=cfg,
                rng=rng,
                start_d=0.0,
                end_d=min(corr["length_m"], 2500.0),
                late_brake_bend_ids=injected_ids if rider == "late_braker" else None,
                base_time=t_start,
            )
            # Strip clean_speed_kmh to keep web/data/fleet_trips.json compact
            for p in trip["points"]:
                p.pop("clean_speed_kmh", None)
                p.pop("dist_m", None)
            trips.append(trip)

    return {
        "simulated": True,
        "seed": cfg["simulator"]["seed"],
        "vehicle_count": n_vehicles,
        "window_days": days,
        "injected_hotspots": injected_hotspots,
        "trips": trips,
    }


def main() -> None:
    data = generate_fleet_trips(n_vehicles=35, days=30)
    out_path = ROOT_DIR / "web" / "data" / "fleet_trips.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    print(
        f"Generated {len(data['trips'])} fleet trips across {data['vehicle_count']} vehicles "
        f"over {data['window_days']} days with {len(data['injected_hotspots'])} injected hotspots."
    )


if __name__ == "__main__":
    main()
