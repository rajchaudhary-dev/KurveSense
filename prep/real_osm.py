"""Fetch OSM roads around the Brazil PVS trips and export bends/junctions for Drive replay."""

import csv
import json
import math
from typing import Any

from prep.bends import detect_bends_on_samples
from prep.config import ROOT_DIR, load_config
from prep.fetch import fetch_overpass
from prep.roads import extract_osm_features, resample_polyline


def main() -> None:
    cfg = dict(load_config())
    # Include unclassified & residential in Brazil PVS corridors since PVS trips drive on local roads
    cfg["main_road_classes"] = cfg["main_road_classes"] + cfg["side_road_classes"]
    cfg["assumed_desired_speeds_kmh"] = {
        **cfg["assumed_desired_speeds_kmh"],
        "unclassified": 40,
        "residential": 30,
    }
    data_dir = ROOT_DIR / "web" / "data"
    lats: list[float] = []
    lons: list[float] = []
    for csv_path in sorted((data_dir / "pvs_original").glob("*/dataset_gps.csv")):
        with open(csv_path, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                lats.append(float(row["latitude"]))
                lons.append(float(row["longitude"]))
    pad = 0.015
    s, w, n, e = min(lats) - pad, min(lons) - pad, max(lats) + pad, max(lons) + pad

    all_classes = "|".join(cfg["main_road_classes"] + cfg["side_road_classes"])
    cache_path = ROOT_DIR / "prep" / "cache" / "osm_brazil_pvs.json"
    if cache_path.exists():
        with open(cache_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    else:
        q = (
            f"[out:json][timeout:180];\n"
            f'way["highway"~"^({all_classes})$"]({s:.5f},{w:.5f},{n:.5f},{e:.5f});\n'
            f"out body;\n>;\nout skel qt;"
        )
        raw = fetch_overpass(
            q,
            cfg["overpass_urls"] + ["https://overpass.private.coffee/api/interpreter"],
        )
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(raw, f)

    features = extract_osm_features(raw, cfg)
    origin = features["origin"]
    nodes_xy = features["nodes_xy"]
    nodes_latlon = features["nodes_latlon"]
    node_arms = features.get("node_arms", {})
    step_m = float(cfg["resample_step_m"])

    all_bends: list[dict[str, Any]] = []
    all_junctions: list[dict[str, Any]] = []
    exported_corridors: list[dict[str, Any]] = []

    for corr in features["corridors"]:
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
                        "corridor_id": f"br_{corr['corridor_id']}",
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
            b["corridor_id"] = f"br_{corr['corridor_id']}"
            b["bend_id"] = f"br_{corr['corridor_id']}_b{idx + 1}"
            all_bends.append(b)

        for j in corr_juncs:
            j["on_bend"] = any(
                b["start_dist_m"] - 20.0 <= j["dist_m"] <= b["end_dist_m"] + 20.0 for b in bends
            )
            all_junctions.append(j)

        exported_corridors.append(
            {
                "corridor_id": f"br_{corr['corridor_id']}",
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

    out_path = data_dir / "real_osm.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "origin": origin,
                "corridors": exported_corridors,
                "bends": all_bends,
                "junctions": all_junctions,
            },
            f,
        )
    print(
        f"Prepared Brazil OSM: {len(exported_corridors)} corridors, "
        f"{len(all_bends)} bends, {len(all_junctions)} junctions."
    )


if __name__ == "__main__":
    main()
