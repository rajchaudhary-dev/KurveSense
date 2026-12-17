"""Sample 10 detected bends across road classes and radii for satellite verification."""

import json
import random
from pathlib import Path
from typing import Any

from prep.config import ROOT_DIR


def _radius_bucket(r: float) -> str:
    if r < 80:
        return "<80m"
    if r < 150:
        return "80-150m"
    if r < 250:
        return "150-250m"
    return "250-360m"


def sample_10_bends(bends: list[dict[str, Any]], seed: int = 42) -> list[dict[str, Any]]:
    """Stratified random sample of 10 bends across road classes and radius bands."""
    rng = random.Random(seed)
    strata: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for b in bends:
        key = (b["highway"], _radius_bucket(b["radius_m"]))
        strata.setdefault(key, []).append(b)

    keys = sorted(strata.keys())
    rng.shuffle(keys)

    picked: list[dict[str, Any]] = []
    picked_ids: set[str] = set()

    # First pass: 1 from each (highway, radius_bucket) stratum until 10
    for k in keys:
        if len(picked) >= 10:
            break
        choice = rng.choice(strata[k])
        picked.append(choice)
        picked_ids.add(choice["bend_id"])

    # Fill remaining if fewer than 10 strata existed
    remaining = [b for b in bends if b["bend_id"] not in picked_ids]
    rng.shuffle(remaining)
    while len(picked) < 10 and remaining:
        picked.append(remaining.pop())

    return picked


def write_validation_markdown(
    sampled: list[dict[str, Any]],
    out_path: Path = ROOT_DIR / "validation" / "bends_check.md",
) -> None:
    """Write markdown table with 10 sampled bends + 5 empty rows for missed bends."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# M1 Satellite Verification: Ambedkar Nagar, UP",
        "",
        "10 randomly sampled bends stratified across road classes and radius bands (seed=42), plus 5 empty rows to record bends seen on satellite that the detector missed.",
        "",
        "| # | Bend ID | Class | Road | Radius (m) | Deflection (°) | Safe Dry (km/h) | Confidence | Lat, Lon | Satellite Link | Visible on Satellite? | Notes |",
        "|---|---|---|---|---:|---:|---:|---|---|---|---|---|",
    ]
    for idx, b in enumerate(sampled, start=1):
        road = b["ref"] or b["name"] or "(unnamed)"
        lat, lon = b["apex_lat"], b["apex_lon"]
        gmaps = f"https://www.google.com/maps/@?api=1&map_action=map&center={lat},{lon}&zoom=18&basemap=satellite"
        conf = b["confidence"]
        if b["low_confidence_reasons"]:
            conf += f" ({', '.join(b['low_confidence_reasons'])})"
        lines.append(
            f"| {idx} | `{b['bend_id']}` | {b['highway']} | {road} | {b['radius_m']} | "
            f"{b['deflection_deg']} | {b['safe_speed_dry_kmh']} | {conf} | "
            f"`{lat}, {lon}` | [Satellite]({gmaps}) | | |"
        )

    lines.extend(
        [
            "",
            "## Missed Bends (add up to 5 bends seen on satellite that were not detected)",
            "",
            "| # | Road / Location | Lat, Lon | Approx Radius / Severity | Why Missed? (OSM gap / <15° / >360 m / etc.) |",
            "|---|---|---|---|---|",
        ]
    )
    for i in range(1, 6):
        lines.append(f"| MISS-{i} | | | | |")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main() -> None:
    bends_path = ROOT_DIR / "web" / "data" / "bends.json"
    with open(bends_path, "r", encoding="utf-8") as f:
        bends = json.load(f)["bends"]
    sampled = sample_10_bends(bends, seed=42)
    out_path = ROOT_DIR / "validation" / "bends_check.md"
    write_validation_markdown(sampled, out_path)
    print(f"Wrote {len(sampled)} sampled bends + 5 empty rows to {out_path}")


if __name__ == "__main__":
    main()
