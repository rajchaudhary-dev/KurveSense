# KurveSense

**Voice warnings for risky bends and junctions, evidence from repeated hard braking, and a browser-only prototype that runs on open map data.**

Team **PseudoDevs** · Road Safety Hackathon 2027 (CoERS, IIT Madras)

> **Status: working prototype, not a field-tested product.** It has been tested on simulated trips, a small set of real GPS drives from Brazil, and unit tests. It has **not** been tested on a moving vehicle on an Indian road. Every figure in this README is labelled with how it was obtained.

---

## 1. Theme and problem

**Theme:** Theme 1, Safer Speeds on Rural Roads and Highways.

**Problem.** Drivers and riders on rural roads often reach a sharp bend or a junction at a speed that the road shape cannot safely allow, with little early warning. Road authorities usually learn which places are dangerous only after crashes are recorded.

**Road users and place.** Two-wheeler riders, car and bus occupants, and people living beside the road. The prototype is built for **Ambedkar Nagar district, Uttar Pradesh**, and can be rebuilt for another district.

**Evidence of harm.** Figures below were read from the primary sources (MoRTH *Road Accidents in India 2023*, with page and table references in `validation/accident_figures.md`).

| Figure | Value | Source |
|---|---|---|
| Road accidents / deaths in India, 2023 | 4,80,583 / 1,72,890 (about 36 deaths per 100 accidents) | MoRTH 2023, Table 3.5 (p. 44) |
| Over-speeding share of accidents / deaths, 2023 | 68.4% (3,28,727) / 68.1% (1,17,682) | MoRTH 2023, Table 3.1 (p. 40) |
| Curved-road accidents / deaths, 2023 | 58,626 / 22,263: about 12.2% of accidents and 12.9% of deaths, about 38 deaths per 100 accidents (shares and rate are our arithmetic) | MoRTH 2023, Table 3.5 (p. 44) |
| Change on 2022, curved roads | accidents +7.4%, deaths +8.2% | MoRTH 2023, Table 3.5 (p. 44) |
| Accidents / deaths at all junction types, 2023 | 22.6% / 19.9% | MoRTH 2023, para 3.15 (p. 45) |
| T-junctions alone, 2023 | 40,440 accidents, 12,311 deaths | MoRTH 2023, Table 3.6 (p. 46) |
| Rural share of road deaths, 2024 | 70.8%; over-speeding linked to about 70% of crashes | [Hackathon page](https://coers.iitm.ac.in/road-safety-hackathon-2027/) |

Curves are a **minority** of crashes: most accidents are recorded on straight roads. We do not claim curves are the main cause. We target speeds that are too high **for a hazard ahead** (a sharp bend, a junction, a possible blind bend). MoRTH does not report "misjudged curve speed" or blind-bend crashes as separate causes, so we have **no national figure** for them.

## 2. Solution overview

KurveSense is a **website only** (no app, no extra hardware, no camera or ML model). It has three working parts.

| Part | Page | What the user sees |
|---|---|---|
| **Live warnings** | `Live` | Uses the device GPS, finds the next bend or junction on the OpenStreetMap road, and speaks the advisory speed. Weather from Open-Meteo switches between Dry and Wet. |
| **Replay and demo** | `Drive` | Replays simulated or real GPS trips, or an uploaded CSV/GPX, with the same warnings. Includes **Create trip**: click two points and the browser finds a route and simulates a trip. |
| **Braking hotspots** | `Hotspots` | Finds hard-braking events. A place is flagged **Unsafe** when at least 3 different vehicles brake hard within 50 m, in the same direction, within 30 days. Exports CSV, a print-to-PDF page and a pre-filled email draft. |

**Users.** Drivers and riders (warnings), and district road safety committees or PWD engineers (hotspot evidence).

**Not built yet.** A district screening page that ranks places where the road shape invites too much speed. The Python scoring script and its output exist (`prep/screen.py`, `web/data/district_screen.json`) but there is **no page for it**. See Roadmap.

### Screenshots

| Live | Drive | Hotspots |
|---|---|---|
| ![Live page](docs/Live.png) | ![Drive page](docs/Drive.png) | ![Hotspots page](docs/Hotspots.png) |

Drive and Hotspots screenshots show simulated or Brazilian PVS data, as labelled on the page.

### Novelty (stated carefully)

Curve-speed warnings and design-consistency analysis are established ideas. We do not claim to have invented them. What KurveSense combines is:

- Free, open map data only, with no sensors or hardware.
- Voice-first warnings in a browser, built around advisory speed and required braking.
- A loop from driver warnings to **braking evidence** and a reportable list of repeat-braking sites.
- Honest labelling of simulated data, assumed values and low-confidence map data.

### Road safety impact and how we would measure it

**We have not measured any safety effect.** The prototype has not been used on real roads by real drivers.

*Target outcome:* fewer hard-braking events and lower approach speeds at warned or treated sites.

*Proposed pilot:* choose matched sites, record spot speeds (mean and 85th percentile) and hard-braking rates before and after treatment or warnings, compare with similar untreated sites, then follow crashes over a longer period.

*Evidence from similar measures elsewhere* (physical treatments, not voice warnings, and mostly US studies):

- An FHWA evaluation of improved curve delineation found an [18% reduction in injury and fatal crashes](https://www.fhwa.dot.gov/publications/research/safety/09045/09045.pdf) and 27.5% in dark conditions.
- FHWA [lists](https://highways.dot.gov/sites/fhwa.dot.gov/files/2022-08/07_Enhanced%20Delineation%20for%20Curves_508.pdf) 16% fewer non-intersection fatal and injury crashes for chevron signs.

These results may not transfer to Indian roads, and we found **no evidence on voice warnings**.

## 3. How it works

```
 OpenStreetMap (Overpass)                       Browser (static site, no backend)
        │                                      ┌──────────────────────────────────┐
  prep/ (Python, standard library)             │ Live / Drive: match GPS to road, │
  fetch → roads → bends → junctions ─ JSON ──► │ compute warnings, speak them     │
  fleet / demo_trip (simulation)               │ Hotspots: detect braking, group  │
  screen (offline district scoring)            │ vehicles, export reports         │
                                               └──────────────────────────────────┘
```

**Offline preparation (`prep/`).** Downloads roads, side roads, schools and villages for the district, joins road segments into corridors, resamples every 10 m, finds bends and junctions, and writes JSON files to `web/data/`.

**Bend detection.** A bend is a continuous stretch with radius below `bend_max_radius_m` (500 m) and direction change of at least `bend_min_deflection_deg` (15°). Radius comes from a least-squares circle fit. Turns concentrated at junction nodes are not counted as bends. A bend is marked **low confidence** when the original OSM nodes are more than 50 m apart or one sharp vertex creates the turn. Low-confidence bends show an approximate, rounded-down speed.

**Advisory speed.** `V (km/h) = sqrt(127 × R × (e + f))`

| Mode | Bend friction `f` | Braking friction |
|---|---|---|
| Dry | 0.15 (`TODO-VERIFY`) | 0.35 (`TODO-VERIFY`) |
| Wet | 0.10 (`ASSUMPTION`) | 0.25 (`ASSUMPTION`) |

Banking `e = 0` (`ASSUMPTION`). The result is capped at the road's speed limit or class default. It is an **advisory** speed, not a guarantee that the speed is safe.

**When to warn.** With speed `v` (m/s), distance `d` to the bend, reaction time `t = 2.5 s` (`TODO-VERIFY`):
`a = (v² − V²) / (2 × (d − v × t))`
Green below 1.5 m/s², amber from 1.5, red from 3.0 m/s² or when there is not enough distance. Warnings are spoken once per hazard, at least 8 s ahead (`ASSUMPTION`), and combined when hazards are close.

**Possible blind bend.** A 2D map cannot show what a driver can see. We estimate available sight distance `S = sqrt(8 × R × 5)` (assuming 5 m clearance, `ASSUMPTION`) and compare it with stopping distance. It is a rough flag, not a measurement.

**Junctions.** Junction nodes (3 or more arms) are taken from OSM. In the current build only **crossroads (4 or more arms)** are announced; T-junction warnings are suppressed (see Limitations).

**Hard braking.** Deceleration of 3.0 m/s² or more (`ASSUMPTION`) from GPS speed. Readings are ignored if the time gap exceeds 2 s, speed is below 20 km/h, the GPS accuracy is poor, or the change is physically impossible (over 12 m/s²). 1 Hz GPS smooths short braking and will miss some events.

**Live weather.** On `Live`, Open-Meteo precipitation **automatically** switches Dry/Wet, with no manual override. On `Drive`, Dry/Wet is a manual toggle.

## 4. Setup and run
 
**Requirements:** Python 3.13 (standard library only) and a modern browser. Leaflet 1.9.4 and Google Fonts load from a CDN, so map tiles need internet. There is no `Makefile`.
 
1. Download `KurveSense.zip` from the submission Google Drive folder (link in section 7) and unzip it.
2. Open a terminal in the unzipped `KurveSense` folder (the one containing this README).
 
```bash
# run the site
python -m http.server 8080 -d web
# open http://localhost:8080
 
# run the tests (17 tests)
python -m unittest discover -s tests -v
```

Pages: `/` (Drive), `/live.html`, `/hotspots.html`.

- The prepared data is committed in `web/data/`, so nothing needs downloading to run the demo.
- **Live mode** needs HTTPS or `localhost` for the browser GPS.
- **Rebuilding data** (needs internet for the Overpass API): `python -m prep.bends`, `python -m prep.demo_trip`, `python -m prep.fleet`, `python -m prep.validate_hotspots`, `python -m prep.screen`. These were **not re-run on a fresh clone**.
- To use another district, change `district` in `config.json` and rerun `prep`.
- **Uploading a trip:** CSV or GPX with `trip_id, vehicle_id, timestamp, lat, lon` and optional `speed`.

## 5. Data or components

No hardware. Software and open data only; no component cost.

| Data | Source | Licence | Notes |
|---|---|---|---|
| Roads, side roads, schools, villages (Ambedkar Nagar) | OpenStreetMap via Overpass | ODbL | Extract date not recorded |
| Derived bends, junctions, routing graph | Computed from OSM | ODbL | `web/data/` |
| Simulated trips (3 demo trips, 35-vehicle fleet) | `prep/demo_trip.py`, `prep/fleet.py` | This repo | Labelled **SIMULATED DATA** |
| PVS Brazil GPS trips 3, 5, 6, 9 | Menegazzo and von Wangenheim, UFSC | CC BY-NC-ND 4.0 | Unmodified copies; see `web/data/pvs_original/PVS_NOTICE.md` |
| Weather | Open-Meteo API | See Open-Meteo terms | Live mode only |

**Map data counts (Ambedkar Nagar):** 127 corridors, 693 bends, 1,005 junctions, 1,337 side roads, 11 schools, 103 villages. **643 of the 693 bends (92.8%) are low confidence**, mostly because OSM nodes are sparse. Only 11 schools is almost certainly far fewer than exist, so "no school mapped nearby" does not mean no school.

**Other libraries:** Leaflet 1.9.4 (BSD-2-Clause), Google Fonts and Material Symbols.

## 6. Results

All numbers are from the tests and checks in this repository. Detailed files are in `validation/`.

### Unit tests
`python -m unittest discover -s tests -v` passes **17/17** on a fresh clone. They cover radius recovery on synthetic arcs, rejection of straight roads and gentle curves, corridor joining, T-junction suppression, impossible-GPS rejection, single-vehicle repeats not being flagged, routing, district scoring and simulator behaviour.

### Radius accuracy (synthetic arcs, 2.0 m position noise, 50 random seeds)
Target: radius error below 15% and exactly one bend detected.

| True radius | Pass rate | Median error | Worst error |
|---:|---:|---:|---:|
| 50 m | 44% | 17.9% | 44.4% |
| 75 m | 82% | 7.0% | 24.5% |
| 100 m | 94% | 3.6% | 35.0% |
| 150 m | 100% | 3.5% | 14.1% |
| 200 m | 88% | 2.8% | 54.8% |
| 250 m | 84% | 1.8% | 45.4% |
| 300 m | 68% | 2.3% | 46.0% |
| 350 m | 62% | 3.0% | 100.0% |

Radius estimation is **good in the 75–250 m range, weak for very tight (50 m) and very wide (300 m or more) bends**, where noise can split one bend into two or lose it. The 2 m noise here is a harsh assumption applied to every sample; real OSM error is different. An earlier method did worse (`validation/radius_method_comparison.md`).

### Bend check on satellite imagery
10 detected bends, spread across road classes and radii (34.5 m to 330.1 m). A first pass by **AI visual inspection of satellite images** confirmed **9 as real bends and left 1 unclear**. A team member then **rechecked all 10 by eye** on satellite imagery (details in `validation/bends_check.md`). This is not a field check. It checks that a bend exists, and **does not independently verify the radius or speed**. We did not systematically search for missed bends.

### Real GPS data (Brazil, not Indian roads)
4 PVS trips (4,741 GPS points at 1 Hz). **5 hard-braking events** found (3.08 to 5.31 m/s²), from vehicles 5, 6 and 9. **No site met the 3-vehicle rule**: two different vehicles braked near the same place. This shows how the detector behaves on real driving. It does not show where Indian roads are dangerous.

### Simulated fleet
35 vehicles, 70 trips, 30 days, 4 planted braking places: **4 of 4 found, no false flags**. This is **simulation accuracy only**. We chose where the simulated riders brake, so it shows the flagging logic works, not that real hotspots would be found. Rider mix is 70% normal, 20% late braking and 10% over-speeding (all `ASSUMPTION` values).

### Where it fails or is untested

- **Not tested on a moving vehicle** on any road. Live mode was run only on a stationary desktop.
- **92.8% of detected bends are low confidence**, so their speeds are approximate.
- **Radius error** can be large for tight and very wide bends (table above).
- **Friction, reaction time, braking and blind-bend values are assumptions**, and several are `TODO-VERIFY`. Banking, gradient, night visibility, fog, pavement condition and gravel are **not modelled**.
- **Blind-bend flag** is a 2D estimate and has not been checked on site.
- **T-junction warnings are switched off**, so only crossroads are announced. T-junctions are the largest junction category in MoRTH 2023 (40,440 accidents), so this is a significant gap.
- **1 Hz GPS** misses short braking.
- **OSM gaps:** missing roads, coarse geometry and very few schools.
- **Fog:** no fog handling.
- **Voice-warning timing** has no automated test.
- **No field visit** and no Indian vehicle data.
- **Simulated hotspots are demonstrations, not findings.** Reports made from them are watermarked and cannot be emailed.
- **Licence:** PVS files are CC BY-NC-ND 4.0 and kept unmodified for non-commercial research use.

## 7. Demo and pitch links

- **Demo video:** *coming soon*
- **Pitch deck:** *coming soon*
- **Source code:** this repository (run it locally, see section 4)

<!-- TODO: add the video and deck links before submission -->

## 8. Team

**PseudoDevs**

| Member | Role |
|---|---|
| Raj Chaudhary | Backend |
| Yuvika Chaudhary | Documentation |
| Vaibhav Tripathi | Frontend |
| Ayush Agrahari | Dataset |

## Roadmap

1. District screening page: a ranked list of places where the road shape invites a speed that the next bend or zone cannot safely take, with reasons and low-cost checks to verify on site. The scoring script exists; the page does not.
2. Test Live mode on real rides with consent, and compare warnings with the road.
3. Verify friction, reaction time and blind-bend values against IRC and field measurements.
4. Add fog handling and T-junction warnings.
5. Validate with real Indian GPS data, ideally from fleets such as buses, with proper privacy protection.
6. Pilot at a few sites with a district road safety committee, using the before-and-after plan above.

## Licence and attribution

- Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), available under the ODbL. Derived files in `web/data/` are built from it.
- PVS dataset: J. Menegazzo and A. von Wangenheim, "Multi-Contextual and Multi-Aspect Analysis for Road Surface Type Classification Through Inertial Sensors and Deep Learning," SBESC 2020, doi:10.1109/SBESC51047.2020.9277846. CC BY-NC-ND 4.0. The authors have not reviewed or endorsed KurveSense.
- Weather: [Open-Meteo](https://open-meteo.com/).
- Leaflet, Google Fonts and Material Symbols.
- **AI tools:** Antigravity (Gemini) was used for coding, and Claude (Anthropic) for planning and drafting documentation. The team reviewed the results.
- **Code licence:** MIT (see `LICENSE`). It covers our code only, not the OpenStreetMap-derived data (ODbL) or the PVS files (CC BY-NC-ND 4.0).
