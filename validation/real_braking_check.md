# Real Public Data Braking Check (PVS Brazil, 1 Hz GPS)

- Files processed: 4 (psv3.csv, psv5.csv, psv6.csv, psv9.csv)
- Total GPS points: 4741
- Hard-braking events detected (`>= 3.0 m/s²`, `accuracy <= 25 m`, `speed >= 20 km/h`, `dt <= 2 s`): **5**
- Clustered Unsafe hotspots (`>= 3 vehicles` within 50.0 m): **0**

| # | Trip | Timestamp (UTC) | Lat, Lon | Entry → Exit (km/h) | Decel (m/s²) |
|---|---|---|---|---|---:|
| 1 | `real_psv5` | 2019-12-25T21:17:54.999000+00:00 | `-27.715075, -51.101799` | 29.9 → 18.5 | 3.17 |
| 2 | `real_psv6` | 2019-12-25T21:46:43.999000+00:00 | `-27.69522, -51.111234` | 58.7 → 47.2 | 3.19 |
| 3 | `real_psv9` | 2019-12-26T22:26:18+00:00 | `-27.695015, -51.111329` | 77.3 → 59.5 | 4.94 |
| 4 | `real_psv9` | 2019-12-26T22:26:19+00:00 | `-27.694919, -51.111366` | 59.5 → 40.4 | 5.31 |
| 5 | `real_psv9` | 2019-12-26T22:26:20+00:00 | `-27.694856, -51.11141` | 40.4 → 29.3 | 3.08 |
