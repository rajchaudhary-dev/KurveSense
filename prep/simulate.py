"""Physics-based 1 Hz GPS trip simulator with bend braking, late brakers, and overspeeders."""

import json
import math
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from prep.config import ROOT_DIR, load_config
from prep.roads import latlon_to_xy, resample_polyline, xy_to_latlon


def build_speed_profile(
    start_d: float,
    end_d: float,
    bends: list[dict[str, Any]],
    cruise_ms: float,
    rider_type: str,
    cfg: dict[str, Any],
    rng: random.Random,
    late_brake_bend_ids: set[str] | None = None,
    grid_step_m: float = 2.0,
) -> tuple[list[float], list[float], list[float]]:
    """Build (dist_grid, speed_ms_grid, decel_grid) using backward braking & forward accel passes."""
    sim_cfg = cfg["simulator"]
    accel = float(sim_cfg["normal_accel_ms2"])
    norm_decel = float(sim_cfg["normal_decel_ms2"])
    late_lo, late_hi = sim_cfg["late_braker_decel_range_ms2"]
    norm_f_lo, norm_f_hi = sim_cfg["normal_bend_factor_range"]
    over_f_lo, over_f_hi = sim_cfg["overspeeder_bend_factor_range"]
    late_ids = late_brake_bend_ids or set()

    n = max(2, int(math.ceil((end_d - start_d) / grid_step_m)) + 1)
    dists = [start_d + i * grid_step_m for i in range(n)]
    v_prof = [cruise_ms] * n
    decel_limit = [norm_decel] * n

    for b in bends:
        if b["end_dist_m"] < start_d or b["start_dist_m"] > end_d:
            continue
        safe_ms = float(b["safe_speed_dry_kmh"]) / 3.6
        if rider_type == "normal":
            target_ms = min(cruise_ms, safe_ms * rng.uniform(norm_f_lo, norm_f_hi))
        elif rider_type == "late_braker":
            target_ms = min(cruise_ms, safe_ms * rng.uniform(0.90, 1.00))
            if b["bend_id"] in late_ids:
                hard_d = rng.uniform(late_lo, late_hi)
                # Apply hard-braking capability just before the bend
                for i, d in enumerate(dists):
                    if b["start_dist_m"] - 120.0 <= d <= b["start_dist_m"] + 10.0:
                        decel_limit[i] = hard_d
        elif rider_type == "overspeeder":
            target_ms = min(cruise_ms * 1.15, safe_ms * rng.uniform(over_f_lo, over_f_hi))
        else:
            target_ms = min(cruise_ms, safe_ms)

        for i, d in enumerate(dists):
            if b["start_dist_m"] - 4.0 <= d <= b["end_dist_m"] + 4.0:
                v_prof[i] = min(v_prof[i], target_ms)

    # Backward pass: brake before bends
    for i in range(n - 2, -1, -1):
        ds = dists[i + 1] - dists[i]
        v_allow = math.sqrt(v_prof[i + 1] ** 2 + 2.0 * decel_limit[i] * ds)
        if v_allow < v_prof[i]:
            v_prof[i] = v_allow

    # Forward pass: accelerate out of bends
    for i in range(1, n):
        ds = dists[i] - dists[i - 1]
        v_allow = math.sqrt(v_prof[i - 1] ** 2 + 2.0 * accel * ds)
        if v_allow < v_prof[i]:
            v_prof[i] = v_allow

    return dists, v_prof, decel_limit


def _interp_grid(dists: list[float], vals: list[float], d: float) -> float:
    if d <= dists[0]:
        return vals[0]
    if d >= dists[-1]:
        return vals[-1]
    step = dists[1] - dists[0]
    idx = min(len(dists) - 2, max(0, int((d - dists[0]) / step)))
    frac = (d - dists[idx]) / step
    return vals[idx] + frac * (vals[idx + 1] - vals[idx])


def simulate_trip_on_corridor(
    corr: dict[str, Any],
    cbends: list[dict[str, Any]],
    origin: dict[str, float],
    rider_type: str,
    trip_id: str,
    vehicle_id: str,
    cfg: dict[str, Any],
    rng: random.Random,
    start_d: float = 0.0,
    end_d: float | None = None,
    late_brake_bend_ids: set[str] | None = None,
    base_time: datetime | None = None,
) -> dict[str, Any]:
    """Generate a 1 Hz simulated GPS trip along `corr` with realistic bend speed response."""
    coords_xy = [latlon_to_xy(lat, lon, origin["lat0"], origin["lon0"]) for lat, lon in corr["coords"]]
    samples = resample_polyline(coords_xy, step_m=5.0)
    max_d = samples[-1]["dist_m"] if samples else 0.0
    end_d = min(max_d, end_d if end_d is not None else max_d)

    road_cap = float(corr["maxspeed_kmh"] or corr["assumed_desired_speed_kmh"])
    cruise_ms = road_cap / 3.6
    if rider_type == "overspeeder":
        cruise_ms *= 1.1

    dists, v_prof, _ = build_speed_profile(
        start_d, end_d, cbends, cruise_ms, rider_type, cfg, rng, late_brake_bend_ids
    )

    sim_cfg = cfg["simulator"]
    pos_noise = float(sim_cfg["gps_pos_noise_m"])
    spd_noise = float(sim_cfg["gps_speed_noise_kmh"])
    t0 = base_time or datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)

    points: list[dict[str, Any]] = []
    d = start_d
    t_sec = 0
    s_idx = 0
    while d <= end_d and len(samples) >= 2:
        while s_idx < len(samples) - 2 and samples[s_idx + 1]["dist_m"] < d:
            s_idx += 1
        s0, s1 = samples[s_idx], samples[s_idx + 1]
        span = max(1e-6, s1["dist_m"] - s0["dist_m"])
        frac = max(0.0, min(1.0, (d - s0["dist_m"]) / span))

        clean_x = s0["x"] + frac * (s1["x"] - s0["x"])
        clean_y = s0["y"] + frac * (s1["y"] - s0["y"])
        v_ms = _interp_grid(dists, v_prof, d)
        clean_kmh = round(v_ms * 3.6, 2)

        noisy_x = clean_x + rng.gauss(0.0, pos_noise)
        noisy_y = clean_y + rng.gauss(0.0, pos_noise)
        lat, lon = xy_to_latlon(noisy_x, noisy_y, origin["lat0"], origin["lon0"])
        noisy_kmh = round(max(5.0, clean_kmh + rng.gauss(0.0, spd_noise)), 1)

        points.append(
            {
                "timestamp": (t0 + timedelta(seconds=t_sec)).isoformat(),
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "speed_kmh": noisy_kmh,
                "clean_speed_kmh": clean_kmh,
                "dist_m": round(d, 1),
            }
        )
        d += max(2.0, v_ms)
        t_sec += 1

    road_label = corr["ref"] or corr["name"] or corr["highway"]
    rider_label = rider_type.replace("_", " ").title()
    return {
        "trip_id": trip_id,
        "vehicle_id": vehicle_id,
        "rider_type": rider_type,
        "label": f"{road_label} — {rider_label} ({corr['highway']})",
        "corridor_id": corr["corridor_id"],
        "simulated": True,
        "points": points,
    }
