"""Fetch OSM roads, side roads, schools, and villages for the target district."""

import argparse
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from prep.config import ROOT_DIR, load_config

DEFAULT_CACHE_PATH = ROOT_DIR / "prep" / "cache" / "osm_ambedkar_nagar.json"


def build_overpass_query(cfg: dict[str, Any]) -> str:
    """Build an Overpass QL query for main roads, side roads, schools, and villages."""
    district_name = cfg["district"]["name"]
    all_classes = "|".join(cfg["main_road_classes"] + cfg["side_road_classes"])
    return f"""
[out:json][timeout:180];
area["name"="{district_name}"]["boundary"="administrative"]["admin_level"~"5|6"]->.searchArea;
(
  way["highway"~"^({all_classes})$"](area.searchArea);
  node["amenity"="school"](area.searchArea);
  way["amenity"="school"](area.searchArea);
  node["place"~"^(village|town|hamlet)$"](area.searchArea);
);
out body;
>;
out skel qt;
""".strip()


def fetch_overpass(query: str, urls: list[str]) -> dict[str, Any]:
    """Execute Overpass QL query online with mirror fallback."""
    data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Exception | None = None
    for url in urls:
        req = urllib.request.Request(
            url,
            data=data,
            headers={"User-Agent": "KurveSense/0.1 (Road Safety Hackathon 2027)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_err = exc
    raise RuntimeError(f"All Overpass endpoints failed: {last_err}")


def get_osm_data(
    cfg: dict[str, Any],
    cache_path: Path = DEFAULT_CACHE_PATH,
    refresh: bool = False,
) -> dict[str, Any]:
    """Load cached OSM JSON or fetch online from Overpass API."""
    if cache_path.exists() and not refresh:
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)

    query = build_overpass_query(cfg)
    raw = fetch_overpass(query, cfg["overpass_urls"])
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(raw, f)
    return raw


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch OSM data for KurveSense.")
    parser.add_argument("--refresh", action="store_true", help="Force re-fetch from Overpass")
    args = parser.parse_args()

    cfg = load_config()
    raw = get_osm_data(cfg, refresh=args.refresh)
    elements = raw.get("elements", [])
    ways = sum(1 for e in elements if e.get("type") == "way")
    nodes = sum(1 for e in elements if e.get("type") == "node")
    print(f"Loaded {len(elements)} OSM elements ({ways} ways, {nodes} nodes).")


if __name__ == "__main__":
    main()
