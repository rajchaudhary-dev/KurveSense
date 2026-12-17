# KurveSense

**Warns drivers before a risky bend and finds places where vehicles keep braking hard.**
Road Safety Hackathon 2027 (CoERS, IIT Madras) · Theme 1: Safer Speeds on Rural Roads and Highways.

Static, browser-only web app (HTML/CSS/JS + Leaflet, no backend or database) backed by offline Python OpenStreetMap preparation.

---

## Pages

### 1. Drive (`web/index.html`) — Voice-First Bend Warnings & Replay
- **Map-matched replay & upload:** Replays simulated trips (`Ambedkar Nagar, UP`), real `1 Hz` GPS drives (`PVS Brazil`), or uploaded CSV/GPX files. Shows `"Off mapped road"` instead of guessing when outside covered corridors.
- **Voice-first warnings:** **Start voice** button unlocks browser Speech Synthesis and requests Screen Wake Lock. Announces bends at least `8 s` ahead (or earlier if braking requires it), once per hazard, combining close hazards into one sentence.
- **Safe bend speed & deceleration:** Uses `V = sqrt(127 × R × (e + f))` capped at OSM `maxspeed` or assumed class desired speed, with `green` / `amber` / `red` deceleration thresholds (`config.json`). Low-confidence OSM bends display `approx.` speed and radius rounded down to the nearest `5`.
- **Manual Dry / Wet toggle:** Recalculates safe speeds, stopping distances, and warnings immediately (`f = 0.15` Dry `TODO-VERIFY`, `f = 0.10` Wet `ASSUMPTION`).
- **Additional alerts:** Possible blind-bend estimate (`SSD > sqrt(8 × R × M)`), crossroads (`>= 4` arms) warnings, and `"Over safe speed"` alert while inside a bend.
- **Create trip mode:** Click Start and Destination on the map (snapped within `100 m`), compute the shortest one-way-aware route via Dijkstra (`web/data/graph.json`), simulate Normal / Late braker / Overspeeder trips in the browser, and download CSV. Generated trips are excluded from hotspot reports unless explicitly enabled.

### 2. Hotspots (`web/hotspots.html`) — Hard-Braking Detection & Authority Report
- **Hard-braking detector:** Flags deceleration `>= 3.0 m/s²` (`ASSUMPTION`) from GPS speed, ignoring time gaps `> 2 s`, entry speeds `< 20 km/h`, poor accuracy (`> 25 m`), and impossible jumps (`> 12 m/s²`).
- **Unsafe hotspot clustering:** Flags a site **Unsafe** only when `>= 3` distinct vehicles brake hard within `50 m`, in the same direction (`<= 45°`), within `30 days`. One driver braking repeatedly does not flag a site.
- **Real-drive comparison & simulated fleet:** Includes both a 35-vehicle, 30-day simulated fleet (`4/4` known injected sites found, `0` false flags under `1 Hz` GPS noise — labelled **Simulation accuracy**) and the 4 real Brazil PVS `1 Hz` GPS drives (`5` real hard-braking events detected).
- **Authority report actions:** CSV download, Print-to-PDF (`@media print` with `SIMULATED DATA` watermark), `New / Reported / Inspected` status (`localStorage`), and pre-filled `mailto:` draft (empty recipient, **disabled for simulated data**, nothing sent automatically).

---

## Quick Start

All prepared JSON data is committed in `web/data/`.

```bash
# 1. Serve the static website locally
python -m http.server 8080 -d web
# Open http://localhost:8080/index.html or http://localhost:8080/hotspots.html

# 2. Run unit tests
python -m unittest discover -s tests -v
```

### Re-running Offline Preparation (optional)
```bash
python -m prep.fetch          # Fetch Ambedkar Nagar OSM data (Overpass API)
python -m prep.bends          # Join corridors, detect bends & junctions, export graph
python -m prep.demo_trip      # Generate Drive demo trips
python -m prep.fleet          # Generate 35-vehicle 30-day simulated fleet
python -m prep.real_trips     # Parse Brazil PVS CSVs from dataset/
python -m prep.real_osm       # Fetch Brazil OSM corridors around PVS trips
```

---

## Project Structure

```
config.json          Single central config for all thresholds (ASSUMPTION / TODO-VERIFY)
prep/                Offline Python pipeline (fetch, roads, bends, simulate, fleet, real_trips, real_osm)
web/                 Static frontend (index.html, hotspots.html, js/, css/, data/)
tests/               Unit tests (bends, routing, simulator, hotspots)
validation/          Radius method comparison, 10-bend satellite check, simulation & real braking checks
dataset/             Real 1 Hz GPS sample drives (PVS Brazil)
```

---

## Submission Checklist (M6 — 19 Dec 2026)

| Item | Status | Notes |
|---|---|---|
| Repository with README | ✅ | This file |
| Static site runs locally | ✅ | `python -m http.server 8080 -d web` |
| Unit tests pass | ⚠️ | 15/17 pass; 2 known `test_bends` failures (R=50 m: 15.8% err; R=300 m: split) — documented limitation |
| 10-bend satellite check | ✅ | `validation/bends_check.md` filled (AI visual inspection of Google Maps satellite, 17 Dec 2026) |
| Simulation accuracy documented | ✅ | `validation/hotspots_accuracy.md` (4/4 injected sites, 0 false flags) |
| Real GPS braking check | ✅ | `validation/real_braking_check.md` (5 events on 4 PVS trips) |
| Radius method comparison | ✅ | `validation/radius_method_comparison.md` (50-seed benchmark) |
| Idea note | 🔲 | `submission/idea_note.md` (to create) |
| Pitch deck (≤10 slides) | 🔲 | `submission/pitch_deck.md` (to create) |
| Demo video script (≤2 min) | 🔲 | `submission/demo_video_script.md` (to create) |
| GitHub Pages / Vercel live URL | 🔲 | Deploy after git push |
| Private-window link check | 🔲 | Final verification |

---

## Validation Status (as of 17 Dec 2026)

| Check | Result | Evidence |
|---|---|---|
| Synthetic arc radius error (2 m noise) | 2/4 pass | R=100, 200 m <15%; R=50 m 15.8%, R=300 m splits — `tests/test_bends.py` |
| 10 real bends vs satellite | **All visible** | `validation/bends_check.md` (AI visual inspection, Google Maps satellite) |
| Simulated fleet hotspot recall | 100% (4/4) | `validation/hotspots_accuracy.md` |
| Simulated fleet hotspot precision | 100% (0 FP) | `validation/hotspots_accuracy.md` |
| Real PVS hard-braking events | 5 detected | `validation/real_braking_check.md` |
| Real PVS unsafe clusters | 0 (≥3 veh) | Expected — only 4 trips |

**Disclosure:** Satellite check is AI visual inspection of Google Maps satellite imagery (17 Dec 2026), not a field/surveyor verification. Simulation accuracy is on 1 Hz noisy synthetic GPS, **not** real-world accuracy.

---

## Known Limits
- No field test conducted; validation uses synthetic geometry, simulated fleet, satellite imagery, and public `1 Hz` GPS traces.
- Banking (`e = 0`), road gradient, night visibility, and pavement condition are not modelled.
- Wet mode is manual and uses assumed friction values (`f = 0.10`, braking `0.25`).
- Blind-bend sight distance is a 2D geometric approximation assuming the bend is longer than `S`.
- `1 Hz` GPS smooths short braking and will miss some hard-braking events.
- Rural OSM geometry can be sparse (`> 50 m` node spacing); such bends are flagged `low` confidence and shown as `approx.` values.

---

## Smoke Test (17 Dec 2026)

- **Drive page:** Trip picker (3 simulated + 4 real PVS), Play/Pause/4×, Dry/Wet toggle, voice unlock, Create trip (India only — disabled for real GPS trips), CSV upload/download. No console errors.
- **Hotspots page:** Sim fleet / real PVS / custom toggles, 4 unsafe sites + 5 real events, status persistence (localStorage), CSV export, print watermark, email draft disabled for simulated data. No console errors.

---

## Roadmap / Future Work
- **District-wide proactive bend screening:** Model two-directional approach speeds across all corridors in a district, combine `Δv` with school/village/junction context multipliers to prioritize inspections, and export CSV/GeoJSON inspection lists with IRC (`IRC:67`, `IRC:35`, `IRC:99`) check prompts.
- Field calibration of friction, reaction time, and desired-speed assumptions on Indian rural highways.
- Validation on Indian dashcam/GPS traces where licensing permits.

---

## Credits & Disclosure
- **Map data & tiles:** OpenStreetMap contributors (via Overpass API and OSM tile server).
- **Mapping library:** Leaflet.js.
- **Real public GPS test data:** PVS (Passive Vehicular Sensors, Brazil `1 Hz` GPS).
- **Development:** Built with assistance from AI coding tools.
