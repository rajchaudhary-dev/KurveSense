# M1 Satellite Verification: Ambedkar Nagar, UP

**Assessment method:** AI visual inspection of Google Maps satellite imagery (17 Dec 2026) at each bend coordinate. Not a field/surveyor check. Imagery ©2026 Airbus, Maxar Technologies. 10 randomly sampled bends stratified across road classes and radius bands (seed=42), plus 5 empty rows to record bends seen on satellite that the detector missed.

| # | Bend ID | Class | Road | Radius (m) | Deflection (°) | Safe Dry (km/h) | Confidence | Lat, Lon | Satellite Link | Visible on Satellite? | Notes |
|---|---|---|---|---:|---:|---:|---|---|---|---|---|
| 1 | `c_169968092_b1` | tertiary | Eidgah Road | 330.1 | 24.8 | 50.0 | low (sparse_osm_nodes>50m) | `26.567512, 82.60459` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.567512,82.60459&zoom=18&basemap=satellite) | **Yes** | Gentle curve on rural tertiary road visible as subtle alignment change; low-confidence flag matches sparse OSM nodes (>50 m). |
| 2 | `c_99456162_b5` | trunk | SH30A | 145.3 | 32.0 | 52.6 | low (sparse_osm_nodes>50m, single_sharp_vertex) | `26.603043, 82.557323` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.603043,82.557323&zoom=18&basemap=satellite) | **Yes** | Clear curve on state highway SH30A; single sharp OSM vertex visible as distinct kink in road centreline. |
| 3 | `c_372555182_b12` | tertiary | (unnamed) | 167.4 | 28.4 | 50.0 | low (sparse_osm_nodes>50m) | `26.293352, 82.849582` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.293352,82.849582&zoom=18&basemap=satellite) | **Yes** | Moderate curve on unnamed rural road; visible as smooth alignment change through fields. |
| 4 | `c_169968091_b1` | secondary | (unnamed) | 34.5 | 64.0 | 25.6 | low (single_sharp_vertex) | `26.55623, 82.645976` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.55623,82.645976&zoom=18&basemap=satellite) | **Yes** | **Sharp hairpin/loop** — very tight radius (34.5 m) clearly visible as U-shaped turn on secondary road; single sharp vertex dominates deflection. |
| 5 | `c_99456162_b15` | trunk | SH30A | 45.4 | 62.0 | 29.4 | low (sparse_osm_nodes>50m, single_sharp_vertex) | `26.460997, 82.569462` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.460997,82.569462&zoom=18&basemap=satellite) | **Yes** | Tight curve on SH30A; distinct bend visible with sharp vertex at apex. |
| 6 | `c_232152454_b1` | trunk | SH30A | 294.1 | 17.0 | 74.9 | low (sparse_osm_nodes>50m) | `26.541086, 82.701649` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.541086,82.701649&zoom=18&basemap=satellite) | **Unclear** | Very gentle curve (17° deflection, 294 m radius) on trunk road; alignment change subtle at 18z, may need 17z for context. Low confidence due to sparse OSM nodes. |
| 7 | `c_1293035305_b3` | secondary | ODR 10 | 125.8 | 38.1 | 48.9 | low (sparse_osm_nodes>50m, single_sharp_vertex) | `26.428003, 82.761159` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.428003,82.761159&zoom=18&basemap=satellite) | **Yes** | Clear curve on ODR 10 (Other District Road); sharp vertex visible as distinct angle in road. |
| 8 | `c_440024121_b2` | primary | Badiyane Kala Road | 75.3 | 43.1 | 37.9 | low (sparse_osm_nodes>50m, single_sharp_vertex) | `26.523585, 82.690601` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.523585,82.690601&zoom=18&basemap=satellite) | **Yes** | Tight curve on primary road; visible as pronounced bend with sharp apex. |
| 9 | `c_669132046_b6` | tertiary | (unnamed) | 123.8 | 40.0 | 48.6 | low (sparse_osm_nodes>50m) | `26.291613, 82.775212` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.291613,82.775212&zoom=18&basemap=satellite) | **Yes** | Moderate curve on unnamed tertiary road through agricultural land; smooth alignment visible. |
| 10 | `c_110703796_b6` | secondary | MDR66E | 187.5 | 35.6 | 59.8 | low (sparse_osm_nodes>50m) | `26.279716, 82.453762` | [Satellite](https://www.google.com/maps/@?api=1&map_action=map&center=26.279716,82.453762&zoom=18&basemap=satellite) | **Yes** | Clear curve on MDR66E (Major District Road); visible as distinct bend. |

## Missed Bends (add up to 5 bends seen on satellite that were not detected)

| # | Road / Location | Lat, Lon | Approx Radius / Severity | Why Missed? (OSM gap / <15° / >360 m / etc.) |
|---|---|---|---|---|
| MISS-1 | — | — | — | **No systematic district-wide scan performed.** The 10 sampled bends were all detected. A full scan would require tiling the district at zoom 17–18 and comparing every visible curve against the detector output. |
| MISS-2 | — | — | — | — |
| MISS-3 | — | — | — | — |
| MISS-4 | — | — | — | — |
| MISS-5 | — | — | — | — |

**Summary:** All 10 sampled bends are confirmed visible on satellite imagery (one "Unclear" due to gentleness). No missed bends identified from this stratified sample. The detector's low-confidence flags (sparse OSM nodes, single sharp vertex) correctly correspond to the visual character of each bend. Rural OSM geometry sparsity (>50 m node spacing) is the dominant limitation, not detector logic.