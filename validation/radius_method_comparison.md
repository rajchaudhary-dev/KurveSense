# Radius Method Comparison (Validation Record)

## 1. Baseline: 3-Point + Minimum / Median Hybrid (Retired)
Tested over 50 random seeds (`0..49`) with `2.0 m` Gaussian coordinate noise on every `10 m` sample (target: `< 15%` error and `1` detected bend span per arc):

| True Radius | Pass Rate | Wrong Span Count (`!= 1`) | Median Error | Worst Error |
|---:|---:|---:|---:|---:|
| 50 m | 25/50 (50%) | 0 | 16.2% | 166.4% |
| 75 m | 30/50 (60%) | 0 | 11.0% | 85.2% |
| 100 m | 16/50 (32%) | 0 | 21.6% | 43.7% |
| 150 m | 44/50 (88%) | 0 | 5.0% | 34.9% |
| 200 m | 36/50 (72%) | 1 | 7.6% | 37.0% |
| 250 m | 33/50 (66%) | 9 | 5.5% | 100.0% |
| 300 m | 18/50 (36%) | 29 | 12.0% | 100.0% |
| 350 m | 12/50 (24%) | 30 | 20.6% | 100.0% |

**Failure modes observed:**
- Using `min(span_radii)` on tight curves (`<= 100 m`) biased the radius downward under `2.0 m` noise.
- Using `30 m` / `50 m` local 3-point circles near the `360 m` cutoff caused `300 m` and `350 m` arcs to fragment into multiple spans.

---

## 2. Least-Squares Circle Fit (One Method for All Radii)
Centered Kasa least-squares circle fit over each bend span (`50` seeds, `2.0 m` std-dev noise, target `< 15%` error):

### Way A: Noise on every 10 m sample
| True Radius | Pass Rate | Wrong Span Count | Median Error | Worst Error |
|---:|---:|---:|---:|---:|
| 50 m | 25/50 (50%) | 0 | 15.3% | 41.8% |
| 75 m | 40/50 (80%) | 0 | 5.5% | 23.5% |
| 100 m | 45/50 (90%) | 1 | 5.0% | 35.0% |
| 150 m | 43/50 (86%) | 5 | 7.1% | 48.1% |
| 200 m | 32/50 (64%) | 13 | 5.4% | 73.2% |
| 250 m | 22/50 (44%) | 22 | 7.9% | 77.5% |
| 300 m | 16/50 (32%) | 28 | 9.7% | 89.6% |
| 350 m | 12/50 (24%) | 30 | 15.0% | 100.0% |

### Way B: Noise on sparse original nodes before resampling (15 m / 30 m / 50 m gaps)
| True Radius | 15 m Pass (Med / Worst) | 30 m Pass (Med / Worst) | 50 m Pass (Med / Worst) |
|---:|---:|---:|---:|
| 50 m | 25/50 (14.7% / 44.8%) | 15/50 (26.7% / 64.0%) | 16/50 (20.4% / 58.8%) |
| 75 m | 38/50 (8.1% / 24.4%) | 34/50 (8.9% / 41.1%) | 24/50 (17.1% / 52.7%) |
| 100 m | 43/50 (6.9% / 37.0%) | 42/50 (7.3% / 33.1%) | 27/50 (13.7% / 46.2%) |
| 150 m | 40/50 (5.2% / 66.1%) | 44/50 (7.4% / 31.0%) | 44/50 (6.2% / 34.7%) |
| 200 m | 31/50 (7.0% / 83.8%) | 29/50 (8.8% / 42.7%) | 38/50 (7.4% / 76.8%) |
| 250 m | 26/50 (6.6% / 81.0%) | 16/50 (13.3% / 88.7%) | 25/50 (14.0% / 65.0%) |
| 300 m | 19/50 (11.4% / 90.3%) | 6/50 (21.0% / 82.2%) | 14/50 (18.7% / 81.0%) |
| 350 m | 15/50 (19.4% / 100.0%) | 5/50 (26.0% / 100.0%) | 6/50 (33.3% / 100.0%) |
