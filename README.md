# KurveSense

**Two-in-one rural road safety tool: voice-first safe-speed warnings for riders and sudden-braking hotspot detection for road authorities.**

Team **PseudoDevs** · Road Safety Hackathon 2027 (CoERS, IIT Madras)

> **Status: working browser prototype, not a field-tested product.** Verified on `17/17` unit tests, a `35`-vehicle simulated fleet, `4` real Brazil PVS drives, and a `10`-bend satellite check. It has **not** yet been tested on a moving vehicle on an Indian road. Every figure below is labelled with its source or assumption.

---

## 1. Theme and problem

**Theme:** Theme 1 — Safer Speeds on Rural Roads and Highways.

**Problem.** Drivers and riders on rural roads often approach sharp bends or crossroads faster than the curve geometry safely allows, with little early warning. Road authorities usually discover dangerous bends **only after crashes accumulate**, because near-miss braking is never logged.

**Road users and place.** Two-wheeler riders, car and bus occupants, and roadside residents. Built for **Ambedkar Nagar district, Uttar Pradesh**, and usable anywhere via live 2 km OpenStreetMap lookup.

**Evidence of harm.** Primary figures from MoRTH *Road Accidents in India 2023* (see [validation/accident_figures.md](validation/accident_figures.md)) and the hackathon brief:

| Figure | Value | Source |
|---|---|---|
| Total road accidents / deaths in India (2023) | `4,80,583` / `1,72,890` | MoRTH 2023, Table 3.5 (p. 44) |
| Over-speeding share of accidents / deaths (2023) | `68.4%` (`3,28,727`) / `68.1%` (`1,17,682`) | MoRTH 2023, Table 3.1 (p. 40) |
| Curved-road accidents / deaths (2023) | `58,626` / `22,263` (`12.2%` of accidents, `12.9%` of deaths) | MoRTH 2023, Table 3.5 (p. 44) |
| Junction deaths (2023) | `19.9%` of deaths (`40,440` accidents, `12,311` deaths at T-junctions) | MoRTH 2023, para 3.15 & Table 3.6 |
| Rural share of road deaths (2024) | `70.8%` | [CoERS Hackathon 2027](https://coers.iitm.ac.in/road-safety-hackathon-2027/) |

*Gap:* MoRTH does not separate "misjudged curve speed" or blind-bend crashes, so no national figure exists for those causes.

---

## 2. Solution overview

KurveSense runs today as a **zero-hardware static web app** across three pages, with a **mobile app + community curve feed** planned next:

| Module | Page | What it does |
|---|---|---|
| **Live** | `live.html` | Auto-starts device GPS, fetches live Open-Meteo precipitation (Dry/Wet), loads a `2 km` Overpass road radius outside covered districts, and speaks bend/crossroads warnings. |
| **Drive** | `index.html` | Replays `3` Ambedkar Nagar corridors, `4` real Brazil PVS drives, or uploaded CSV/GPX traces with voice warnings, Dry/Wet toggle, and **Create trip** (Dijkstra shortest-path routing). |
| **Hotspots** | `hotspots.html` | Switches between **Real Brazil PVS** and a **35-vehicle simulated Ambedkar Nagar fleet**; flags sites where `≥ 3` distinct vehicles brake `≥ 3.0 m/s²` within `50 m`, same heading, within `30` days; exports CSV, print-PDF, and email drafts. |

**Users.** Riders and drivers (hands-free speed warnings), and PWD / District Road Safety Committees (ranked hotspot dashboard and exports).

### Screenshots

| Live | Drive | Hotspots |
|---|---|---|
| ![Live page](docs/Live.png) | ![Drive page](docs/Drive.png) | ![Hotspots page](docs/Hotspots.png) |

### Novelty

- **Open map data only:** No extra sensors, cameras, or roadside hardware.
- **Voice-first browser warnings:** Speaks weather-adjusted advisory speeds at least `8 s` before a bend.
- **Closed loop to authorities:** Links rider warnings to multi-vehicle hard-braking clusters (and, in the planned mobile app, GPS-matched community curve photos, upvotes, comments, and PWD status updates).
- **Honest labelling:** Simulated data, assumed constants, and low-confidence OSM bends are labelled on screen and in docs.

### Road safety impact

- **Measured effect:** None yet (not tested on moving vehicles on Indian roads).
- **Illustrative scale (assumption, not a result):** If curve treatments at `5%` of India's `22,263` curve-death sites cut deaths by `18%` (per an [FHWA US curve-delineation study](https://www.fhwa.dot.gov/publications/research/safety/09045/09045.pdf)), **about 200 deaths/year** could be avoided (`~40` at `1%`, `~400` at `10%`). KurveSense ranks sites; authorities still install the physical treatments.
- **Proposed pilot measurement:** Compare mean and 85th-percentile approach speeds and hard-braking rates before and after treatment at matched treated vs. untreated bends.

---

## 3. How it works

```
 OpenStreetMap (Overpass)                    Browser (static site, no backend)
        │                                   ┌──────────────────────────────────────┐
  prep/ (Python stdlib)                     │ Live / Drive: match GPS to corridor, │
  fetch → corridors → 10 m resample         │ compute bend speed, speak ≥ 8 s ahead│
  → Kåsa circle fit → JSON (web/data/) ───► │ Hotspots: detect ≥ 3.0 m/s² braking, │
  fleet / demo_trip (simulation)            │ cluster ≥ 3 vehicles, export reports │
                                            └──────────────────────────────────────┘
```

- **Bend geometry:** Corridors are resampled every `10 m`. Bends (`R < 500 m`, deflection `≥ 15°` in prep / `≥ 25°` for Drive warnings) are fit via centered Kåsa least-squares circle. Turns concentrated at junction nodes are suppressed. Bends with original OSM node gaps `> 50 m` or a single sharp vertex are flagged **low confidence** and shown with an `approx.` speed rounded down to the nearest `5`.
- **Advisory speed:** `V (km/h) = √(127 · R · (e + f))` with `e = 0` (`ASSUMPTION`), Dry `f = 0.15` (`TODO-VERIFY`), Wet `f = 0.10` (`ASSUMPTION`), capped at OSM `maxspeed` or road-class assumed speed.
- **Warning timing:** Required deceleration `a = (v² − V²) / (2 · (d − v · t))` with `t = 2.5 s` (`TODO-VERIFY`). Green `< 1.5 m/s²`, amber `≥ 1.5 m/s²`, red `≥ 3.0 m/s²`. Spoken once per hazard `≥ 8 s` ahead (`ASSUMPTION`).
- **Blind-bend & junctions:** Sight distance `S = √(8 · R · 5)` (`ASSUMPTION`) flags possible blind bends. Crossroads (`≥ 4` arms) are announced; T-junction warnings are currently suppressed.
- **Hard braking:** Deceleration `≥ 3.0 m/s²` (`ASSUMPTION`) from GPS speed, filtering out gaps `> 2 s`, speeds `< 20 km/h`, accuracy `> 25 m`, and impossible jumps `> 12 m/s²`.

---

## 4. Setup and run

**Requirements:** Python 3.13 (standard library only) and a modern browser with internet for Leaflet CDN, OSM tiles, and Open-Meteo/Overpass APIs.

```bash
# 1. Start the static web server from the repository root
python -m http.server 8080 -d web

# 2. Open in browser:
#    http://localhost:8080/           (Drive)
#    http://localhost:8080/live.html   (Live — requires localhost or HTTPS for GPS)
#    http://localhost:8080/hotspots.html (Hotspots)

# 3. Run unit tests (17 tests)
python -m unittest discover -s tests -v
```

Prepared Ambedkar Nagar data and original Brazil PVS CSVs are already in `web/data/`. To rebuild data for another district, update `district` in `config.json` and run `prep/bends.py`, `prep/demo_trip.py`, `prep/fleet.py`, and `prep/validate_hotspots.py`.

---

## 5. Data and components

**Hardware cost:** `₹0` (software and open data only).

| Dataset / Library | Source | Licence | Notes |
|---|---|---|---|
| Ambedkar Nagar roads, junctions, side roads, schools, villages | OpenStreetMap (Overpass) | ODbL | `127` corridors, `693` bends (`643` / `92.8%` low confidence), `1,005` junctions, `1,337` side roads, `11` schools, `103` villages |
| Simulated trips & 35-vehicle fleet | `prep/demo_trip.py`, `prep/fleet.py` | MIT (this repo) | Labelled `SIMULATED DATA` on screen and in exports |
| Brazil PVS GPS drives (`psv3`, `psv5`, `psv6`, `psv9`) | Menegazzo & von Wangenheim, UFSC | CC BY-NC-ND 4.0 | Unmodified copies in `web/data/pvs_original/` (see `PVS_NOTICE.md`) |
| Live weather | Open-Meteo API | Open-Meteo terms | Used in `Live` mode only |
| Map UI & fonts | Leaflet 1.9.4, Google Fonts | BSD-2-Clause / SIL OFL | Loaded via CDN |

---

## 6. Results

| Check | Result | Conditions & Notes |
|---|---|---|
| **Unit tests** | **17 / 17 passed** (`0.625 s`) | Geometry, routing, simulator, T-junction suppression, impossible-GPS filter, and hotspot clustering. |
| **Synthetic radius accuracy** | `82%–100%` pass for `75–250 m`; `44%` at `50 m`; `62%–68%` at `300–350 m` | `50` random seeds with `2.0 m` noise per `10 m` sample; target error `< 15%` (`validation/radius_method_comparison.md`). |
| **Satellite bend check** | `9 / 10` confirmed real bends; `1` (`294 m` gentle curve) unclear | Visual imagery check (`validation/bends_check.md`); confirms bend existence, not field speed/radius. |
| **Real Brazil PVS drives** | `5` hard-braking events (`3.08–5.31 m/s²`) across `4,741` points (`psv5`, `psv6`, `psv9`) | `2` vehicles braked near the same spot; `0` sites met the `3`-vehicle threshold. |
| **Simulated fleet** | `4 / 4` planted hotspots found, `0` false flags across `26` events | Simulation accuracy only (`35` vehicles, `70` trips, `30` days, `70%` normal / `20%` late / `10%` overspeeder). |

### Where it fails or is untested

- **No moving-vehicle road test:** Live mode has only been run stationary on a desktop.
- **Sparse rural OSM (`92.8%` low confidence):** Coarse node spacing forces approximate speed estimates.
- **Unmodelled physics:** Banking (`e = 0`), gradient, fog, night visibility, and loose gravel are not modelled.
- **T-junctions suppressed:** T-junction voice alerts are disabled (`12,311` deaths in MoRTH 2023), leaving only crossroads alerts active.
- **1 Hz GPS smoothing:** Short braking spikes can be missed without phone accelerometer data.
- **Voice timing:** Tested manually, not covered by an automated unit test.

---

## 7. Demo and pitch links

- **Demo video:** [Google Drive](https://drive.google.com/file/d/17pkj9cR3Mes9PYt0vAAbaqs4U2LWbu4g/view?usp=sharing)
- **Pitch deck:** [Google Drive](https://drive.google.com/file/d/1D2swUnhRa0TdFMdxMafhTUsIAOPr5mqR/view?usp=sharing)
- **Idea submission:** [Google Drive](https://drive.google.com/file/d/1ch3ZW3ymLRjUxQbwOcjlQuPBDgsZ_1Z-/view?usp=sharing)
- **Repository:** [github.com/rajchaudhary-dev/KurveSense](https://github.com/rajchaudhary-dev/KurveSense)

---

## 8. Team & roadmap

**Team PseudoDevs**

| Member | Contribution |
|---|---|
| **Raj Chaudhary** | OSM bend/junction pipeline, physics simulator, and tests |
| **Vaibhav Tripathi** | Live, Drive, and Hotspots maps and voice UI |
| **Yuvika Chaudhary** | Data verification and validation, README, and pitch material |
| **Ayush Agrahari** | OSM extract, PVS Brazil data, and licence notices |

**Next steps:**
1. **Moving-ride field tests:** Verify voice-warning lead time and calibrate Dry/Wet friction on real rides.
2. **Mobile app & community curve feed:** Background alerts, accelerometer braking capture, curve photo + note uploads, GPS-matched nearby feed with upvotes/comments, and PWD status updates (`Inspected` / `Fixed`).
3. **District rollout:** Re-enable T-junction handling, add fog support, and surface offline district screening (`prep/screen.py`).

### Licence & attribution

Code is licensed under **MIT** ([LICENSE](LICENSE)). Map data © OpenStreetMap contributors (**ODbL**); PVS dataset by J. Menegazzo & A. von Wangenheim (**CC BY-NC-ND 4.0**, unmodified for non-commercial research; authors have not reviewed or endorsed KurveSense). Weather via Open-Meteo. AI coding tools (Antigravity / Gemini and Claude) were used for code drafting and documentation, reviewed by the team.
