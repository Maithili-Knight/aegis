# AEGIS Sensor Anomaly Detection Report

## 1. Architecture: Separation of Data Validation and ML Anomaly Detection

[anomaly.py](../../ml/anomaly.py) enforces a strict two-layer boundary so telemetry acquisition faults are never misdiagnosed as mechanical equipment failures:

1. **Layer 1 — Deterministic Sensor Validation (`validate_sensor_payload`)**:
   - **`INSUFFICIENT_HISTORY`**: Flags payloads when available history count falls below `min_history_cycles`.
   - **`INVALID_PHYSICAL_RANGE`**: Rejects booleans, non-numeric strings, `+/-inf`, negative dispersion metrics (`std`, `range`, `cv`, `rms`), and out-of-range transducer readings (`PS1`/`PS2`: `0–400 bar`, `PS3`: `0–100 bar`, `EPS1`: `0–50,000 W`, `FS1`: `0–500 l/min`, `VS1`: `0–100 mm/s`, `SE`: `0–105 %`).
   - **`MISSING_DATA`**: Flags absent keys or `NaN` values and identifies the affected sensor channel(s).
   - **`STALE_DATA`**: Flags readings whose UTC timestamp age exceeds `max_staleness_seconds` (default `300 s`).
   - Validation failures short-circuit before ML scoring (`validation_passed=False`) so corrupted telemetry never enters the `IsolationForest`.
2. **Layer 2 — Unsupervised Isolation Forest (`detect_anomaly`)**:
   - Scores validated 26-feature pump-circuit telemetry against the learned healthy baseline (`validation_passed=True`, returning `NORMAL` or `ML_BEHAVIORAL_ANOMALY`, normalized `anomaly_score`, `raw_decision_score`, and `affected_sensors` ranked by robust MAD deviation).

---

## 2. Training Cohort & Feature Selection

- **Training Split**: Exclusively healthy-pump observations (`internal_pump_leakage == 0`) from `ml/data/processed/train.csv` (`978` cycles across `67` blocks). `test.csv` was completely excluded from fitting.
- **Selected Features (`26` Pump-Circuit Channels)**: Non-redundant `KEEP` features from `SE` (`%`), `FS1` (`l/min`), `EPS1` (`W`), `PS1`–`PS3` (`bar`), and `VS1` (`mm/s`). Cooling-loop channels (`CE`, `CP`, `TS1`–`TS4`, `PS4`–`PS6`, `FS2`) were excluded because their variance reflects thermal/cooler test conditions rather than hydraulic pump anomalies.
- **Model Artifact**: `ml/models/v1.0.0/isolation_forest_anomaly.joblib` (`RobustScaler` + `IsolationForest(n_estimators=200, contamination=0.05, random_state=42)`).

---

## 3. Observed Results (Train Cohort vs. Untouched Test Set)

| Dataset Split | Subgroup | Cycles (`n`) | Flagged Anomaly Rate | Mean Decision Score |
| :--- | :--- | ---: | ---: | ---: |
| **Train Cohort** | `class_0` (Normal pump) | `978` | `5.01%` | `+0.0794` |
| **Train Cohort** | `class_1` (Weak leakage) | `392` | `56.38%` | `-0.0563` |
| **Train Cohort** | `class_2` (Severe leakage) | `392` | `87.50%` | `-0.0703` |
| **Held-Out Test** | `class_0` (Normal pump) | `243` | `5.76%` (`0.00%` on steady-state `n=20`) | `+0.0256` |
| **Held-Out Test** | `class_1` (Weak leakage) | `100` | `60.00%` | `-0.0463` |
| **Held-Out Test** | `class_2` (Severe leakage) | `100` | `72.00%` | `-0.0875` |

Mean `decision_function` scores separate monotonically across health grades on unseen test blocks (`+0.0256 -> -0.0463 -> -0.0875`).

---

## 4. Limitations of Unsupervised Anomaly Detection

1. **Anomaly ≠ Confirmed Failure**: `IsolationForest` flags statistical novelty relative to the `978` normal training cycles. Novel load regimes, warm-up transients, or sensor drift can trigger high anomaly scores without mechanical damage; conversely, gradual degradation inside overlapping operating manifolds (`28%` of `class_2` and `40%` of `class_1` test cycles) is missed by an unsupervised `5%`-contamination boundary.
2. **Contamination Sensitivity**: `contamination=0.05` forces an expected ~`5%` false-alarm baseline on normal cycles (`5.76%` on test `class_0`, driven by warm-up `stable_flag == 1` transients).
3. **No Fault-Mode Discrimination**: Unlike the supervised `HistGradientBoostingClassifier` (`0.9708` test Macro F1), `IsolationForest` cannot distinguish weak leakage from severe leakage or non-pump faults — it serves strictly as an early-warning novelty layer alongside supervised diagnostics.
4. **Cycle-Window Assumption**: Expects complete 26-feature cycle aggregations; partial raw readings are handled by Layer 1 `MISSING_DATA` validation rather than silently imputed inside anomaly scoring.
