"""Offline district road-safety screening for KurveSense (M4)."""

import json
import math
import shutil
from typing import Any

from prep.config import CONFIG_PATH, ROOT_DIR, load_config
from prep.roads import latlon_to_xy


def _forward_arriving_speeds(
    corridor_len_m: float,
    bends: list[dict[str, Any]],
    cruise_ms: float,
    accel_ms2: float,
    decel_ms2: float,
    reverse: bool = False,
) -> dict[str, float]:
    """Model operating speed along a corridor in one direction and return arriving speed (km/h) per bend."""
    if not bends:
        return {}

    # Orient bend intervals along the travel direction [0 .. corridor_len_m]
    oriented: list[tuple[float, float, dict[str, Any]]] = []
    for b in bends:
        if not reverse:
            s_d, e_d = float(b["start_dist_m"]), float(b["end_dist_m"])
        else:
            s_d = max(0.0, corridor_len_m - float(b["end_dist_m"]))
            e_d = max(s_d, corridor_len_m - float(b["start_dist_m"]))
        oriented.append((s_d, e_d, b))
    oriented.sort(key=lambda x: x[0])

    # Single-pass forward acceleration from corridor start / previous bend exit
    arriving: dict[str, float] = {}
    prev_end_d = 0.0
    prev_exit_ms = cruise_ms
    for s_d, e_d, b in oriented:
        gap = max(0.0, s_d - prev_end_d)
        arr_ms = min(cruise_ms, math.sqrt(prev_exit_ms ** 2 + 2.0 * accel_ms2 * gap))
        arriving[b["bend_id"]] = round(arr_ms * 3.6, 1)
        safe_ms = float(b["safe_speed_dry_kmh"]) / 3.6
        prev_exit_ms = min(arr_ms, safe_ms)
        prev_end_d = e_d
    return arriving


def score_bend_site(
    bend: dict[str, Any],
    arriving_fwd_kmh: float,
    arriving_rev_kmh: float,
    has_school: bool,
    has_village: bool,
    has_junction: bool,
    cfg: dict[str, Any],
) -> dict[str, Any]:
    """Compute Δv, context multiplier, inspection priority score, reasons, and IRC checks."""
    safe_dry = float(bend["safe_speed_dry_kmh"])
    arriving_max = max(arriving_fwd_kmh, arriving_rev_kmh)
    delta_v = max(0.0, round(arriving_max - safe_dry, 1))

    cm = cfg["context_multipliers"]
    mult = 1.0
    context_tags: list[str] = []
    if has_school:
        mult *= float(cm["school_within_150m"])
        context_tags.append("school within 150 m")
    if has_village:
        mult *= float(cm["village"])
        context_tags.append("near village")
    if has_junction:
        mult *= float(cm["junction"])
        context_tags.append("junction nearby")
    mult = min(float(cm["cap"]), round(mult, 3))

    score = round(100.0 * min(delta_v / 40.0, 1.0) * mult, 1)

    reasons: list[str] = []
    if delta_v > 0:
        reasons.append(
            f"Approach speed {arriving_max:.0f} km/h into R={bend['radius_m']} m bend (safe {safe_dry:.0f} km/h, Δv={delta_v:.1f} km/h)"
        )
    else:
        reasons.append(f"Bend R={bend['radius_m']} m (safe {safe_dry:.0f} km/h) matches approach speed")
    if context_tags:
        reasons.append("Context: " + ", ".join(context_tags))
    if bend.get("confidence") == "low":
        reasons.append("LOW CONFIDENCE OSM geometry (" + ", ".join(bend.get("low_confidence_reasons", [])) + ")")

    checks = ["Existing warning signs", "Chevrons (IRC:67)", "Road markings (IRC:35)"]
    if has_school or has_village or delta_v >= 20.0:
        checks.append("Traffic calming (IRC:99)")

    return {
        **bend,
        "arriving_fwd_kmh": arriving_fwd_kmh,
        "arriving_rev_kmh": arriving_rev_kmh,
        "arriving_max_kmh": arriving_max,
        "delta_v_kmh": delta_v,
        "context_multiplier": mult,
        "context_tags": context_tags,
        "score": score,
        "reasons": "; ".join(reasons),
        "checks": checks,
    }


def run_screening() -> list[dict[str, Any]]:
    """Run district screening across all Ambedkar Nagar corridors and export JSON."""
    cfg = load_config()
    data_dir = ROOT_DIR / "web" / "data"
    shutil.copy2(CONFIG_PATH, data_dir / "config.json")

    with open(data_dir / "roads.json", "r", encoding="utf-8") as f:
        roads = json.load(f)
    with open(data_dir / "bends.json", "r", encoding="utf-8") as f:
        bends = json.load(f)["bends"]
    with open(data_dir / "junctions.json", "r", encoding="utf-8") as f:
        junctions = json.load(f)["junctions"]
    with open(data_dir / "context.json", "r", encoding="utf-8") as f:
        context = json.load(f)

    origin = roads["origin"]
    corridors = {c["corridor_id"]: c for c in roads["corridors"]}
    bends_by_corr: dict[str, list[dict[str, Any]]] = {}
    for b in bends:
        bends_by_corr.setdefault(b["corridor_id"], []).append(b)

    schools_xy = [latlon_to_xy(s["lat"], s["lon"], origin["lat0"], origin["lon0"]) for s in context["schools"]]
    villages_xy = [latlon_to_xy(v["lat"], v["lon"], origin["lat0"], origin["lon0"]) for v in context["villages"]]
    juncs_xy = [latlon_to_xy(j["lat"], j["lon"], origin["lat0"], origin["lon0"]) for j in junctions]

    cm = cfg["context_multipliers"]
    sch_r = float(cm["school_radius_m"])
    vil_r = float(cm.get("village_radius_m", 300.0))
    jnc_r = float(cm.get("junction_radius_m", 100.0))
    accel = float(cfg["district_accel_ms2"])
    decel = float(cfg["district_decel_ms2"])

    sites: list[dict[str, Any]] = []
    for cid, corr in corridors.items():
        cbends = bends_by_corr.get(cid, [])
        if not cbends:
            continue
        cap_kmh = float(corr["maxspeed_kmh"] or corr["assumed_desired_speed_kmh"])
        cruise_ms = cap_kmh / 3.6
        c_len = float(corr["length_m"])

        fwd_map = _forward_arriving_speeds(c_len, cbends, cruise_ms, accel, decel, reverse=False)
        rev_map = _forward_arriving_speeds(c_len, cbends, cruise_ms, accel, decel, reverse=True)

        for b in cbends:
            bx, by = latlon_to_xy(b["apex_lat"], b["apex_lon"], origin["lat0"], origin["lon0"])
            has_school = any(math.hypot(bx - sx, by - sy) <= sch_r for sx, sy in schools_xy)
            has_village = any(math.hypot(bx - vx, by - vy) <= vil_r for vx, vy in villages_xy)
            has_junction = any(math.hypot(bx - jx, by - jy) <= jnc_r for jx, jy in juncs_xy)

            sites.append(
                score_bend_site(
                    b,
                    fwd_map.get(b["bend_id"], cap_kmh),
                    rev_map.get(b["bend_id"], cap_kmh),
                    has_school,
                    has_village,
                    has_junction,
                    cfg,
                )
            )

    sites.sort(key=lambda s: (s["score"], s["delta_v_kmh"]), reverse=True)
    with open(data_dir / "district_screen.json", "w", encoding="utf-8") as f:
        json.dump(
            {
                "district": cfg["district"],
                "note": "Score orders inspections and is not a crash probability.",
                "sites": sites,
            },
            f,
            indent=2,
        )
    return sites


if __name__ == "__main__":
    ranked = run_screening()
    hi = sum(1 for s in ranked if s["confidence"] == "normal")
    print(f"Screened {len(ranked)} bend sites ({hi} high-confidence). Top score: {ranked[0]['score'] if ranked else 0}")
