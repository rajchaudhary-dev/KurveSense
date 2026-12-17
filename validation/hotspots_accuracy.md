# Hotspot Detector Simulation Accuracy

**Note:** This is **simulation accuracy** on 1 Hz noisy synthetic GPS trips, **not** real-world accuracy.

- Fleet: 35 vehicles, 70 trips over 30 days
- Hard braking events detected (`>= 3.0 m/s²`): 26
- Injected known hotspots: 4
- Flagged hotspots (`>= 3 vehicles` within 50.0 m): 4
- True positives (known sites found): **4 / 4** (Recall: 100.0%)
- False positives (false flags): **0** (Precision: 100.0%)
