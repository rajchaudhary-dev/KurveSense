"""Check low-confidence bend counts for any Indian district via Overpass."""

import sys

from prep.config import load_config
from prep.fetch import fetch_overpass
from prep.roads import extract_osm_features, resample_polyline
from prep.bends import detect_bends_on_samples


def main() -> None:
    district = sys.argv[1] if len(sys.argv) > 1 else "Lucknow"
    cfg = dict(load_config())
    classes = "|".join(cfg["main_road_classes"])
    q = (
        f'[out:json][timeout:180];\n'
        f'area["name"="{district}"]["boundary"="administrative"]["admin_level"~"5|6"]->.a;\n'
        f'way["highway"~"^({classes})$"](area.a);\n'
        f'out body; >; out skel qt;'
    )
    raw = fetch_overpass(q, cfg["overpass_urls"])
    feat = extract_osm_features(raw, cfg)
    step_m = float(cfg["resample_step_m"])
    by_cls: dict[str, list[int]] = {}
    tot = 0
    for corr in feat["corridors"]:
        coords = [feat["nodes_xy"][n] for n in corr["node_ids"]]
        samples = resample_polyline(coords, step_m=step_m)
        bends = detect_bends_on_samples(samples, cfg, corridor_meta=corr, origin=feat["origin"])
        for b in bends:
            tot += 1
            c = b["highway"]
            by_cls.setdefault(c, [0, 0, 0, 0])
            by_cls[c][0] += 1
            if b["confidence"] == "low":
                by_cls[c][1] += 1
            if any("sparse" in r for r in b["low_confidence_reasons"]):
                by_cls[c][2] += 1
            if any("sharp" in r for r in b["low_confidence_reasons"]):
                by_cls[c][3] += 1

    print(f"{district}: {len(feat['corridors'])} corridors, {tot} bends")
    for c in ["trunk", "primary", "secondary", "tertiary"]:
        t, l, sp, sh = by_cls.get(c, [0, 0, 0, 0])
        pct = (l / t * 100) if t else 0.0
        print(f"  {c:10s}: {l:3d}/{t:3d} low ({pct:5.1f}%) [sparse>50m: {sp}, sharp_vertex: {sh}]")
    tot_low = sum(v[1] for v in by_cls.values())
    print(f"  TOTAL     : {tot_low:3d}/{tot:3d} low ({(tot_low/tot*100) if tot else 0:5.1f}%)")


if __name__ == "__main__":
    main()
