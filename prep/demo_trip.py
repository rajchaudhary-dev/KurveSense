"""Generate simulated demo trips (Normal, Late Braker, Overspeeder) for Drive page."""

import json
import random
import shutil
from datetime import datetime, timedelta, timezone
from typing import Any

from prep.config import CONFIG_PATH, ROOT_DIR, load_config
from prep.simulate import simulate_trip_on_corridor


def generate_demo_trips(seed: int | None = None) -> list[dict[str, Any]]:
    """Build demo trips showcasing Normal, Late Braker, and Overspeeder rider types."""
    cfg = load_config()
    rng = random.Random(seed if seed is not None else int(cfg["simulator"]["seed"]))

    out_dir = ROOT_DIR / "web" / "data"
    with open(out_dir / "roads.json", "r", encoding="utf-8") as f:
        roads_data = json.load(f)
    with open(out_dir / "bends.json", "r", encoding="utf-8") as f:
        bends_data = json.load(f)

    origin = roads_data["origin"]
    corridors = {c["corridor_id"]: c for c in roads_data["corridors"]}
    bends_by_corr: dict[str, list[dict[str, Any]]] = {}
    for b in bends_data["bends"]:
        bends_by_corr.setdefault(b["corridor_id"], []).append(b)

    scored: list[tuple[int, int, str]] = []
    for cid, c in corridors.items():
        if c["length_m"] < 800:
            continue
        cbends = bends_by_corr.get(cid, [])
        hi_conf = [
            b for b in cbends
            if b["confidence"] == "normal" and b["safe_speed_dry_kmh"] < b["road_speed_cap_kmh"]
        ]
        if hi_conf:
            scored.append((len(hi_conf), len(cbends), cid))
    scored.sort(reverse=True)

    if not scored:
        return []

    base_time = datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)
    trips: list[dict[str, Any]] = []
    rider_types = ["normal", "overspeeder", "late_braker"]

    for idx, (_, _, cid) in enumerate(scored[:3]):
        corr = corridors[cid]
        cbends = bends_by_corr.get(cid, [])
        hi_bends = [b for b in cbends if b["confidence"] == "normal"]
        mid_d = hi_bends[len(hi_bends) // 2]["apex_dist_m"] if hi_bends else corr["length_m"] / 2
        start_d = max(0.0, mid_d - 900.0)
        end_d = min(corr["length_m"], mid_d + 900.0)
        fixed_hotspot_ids = {hi_bends[0]["bend_id"]} if hi_bends else set()
        rider_type = rider_types[idx % len(rider_types)]

        trip = simulate_trip_on_corridor(
            corr=corr,
            cbends=cbends,
            origin=origin,
            rider_type=rider_type,
            trip_id=f"sim_demo_{idx + 1}_{cid}",
            vehicle_id=f"SIM-VEH-{idx + 1:02d}",
            cfg=cfg,
            rng=rng,
            start_d=start_d,
            end_d=end_d,
            late_brake_bend_ids=fixed_hotspot_ids if rider_type == "late_braker" else None,
            base_time=base_time + timedelta(minutes=15 * idx),
        )
        road_name = corr["ref"] or corr["name"] or corr["highway"]
        trip["label"] = f"Ambedkar Nagar {idx + 1}: {road_name} ({corr['highway']}, {len(hi_bends)} bends)"
        trips.append(trip)

    return trips


def main() -> None:
    load_config()
    out_dir = ROOT_DIR / "web" / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(CONFIG_PATH, out_dir / "config.json")

    trips = generate_demo_trips()
    with open(out_dir / "sample_trips.json", "w", encoding="utf-8") as f:
        json.dump({"simulated": True, "trips": trips}, f, indent=2)
    print(f"Generated {len(trips)} physics-simulated demo trips.")


if __name__ == "__main__":
    main()
