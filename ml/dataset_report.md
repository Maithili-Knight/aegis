# AEGIS Dataset Exploration & Preprocessing Report

## 1. Original Source and Citation

- **Dataset Name**: Condition Monitoring of Hydraulic Systems (UCI Machine Learning Repository, Dataset ID 447)
- **Official Source**: https://archive.ics.uci.edu/dataset/447/condition+monitoring+of+hydraulic+systems
- **Creator**: Nikolai Helwig, ZeMA gGmbH (Zentrum für Mechatronik und Automatisierungstechnik), Saarbrücken, Germany
- **Donors**: M. Bastuck, T. Schneider (April 2018)
- **Primary Citation**:
  > Nikolai Helwig, Eliseo Pignanelli, Andreas Schütze, "Condition Monitoring of a Complex Hydraulic System Using Multivariate Statistics," *Proc. IEEE International Instrumentation and Measurement Technology Conference (I2MTC)*, Pisa, Italy, May 11–14, 2015, pp. 210–215, doi: `10.1109/I2MTC.2015.7151267`.

---

## 2. Dataset Structure, Number of Files, and Cycle Mechanics

The raw archive (`76,601,704` bytes) extracts into **20 tab-delimited text files** inside `ml/data/raw/`:

- **17 sensor matrix files** (`PS1.txt`–`PS6.txt`, `EPS1.txt`, `FS1.txt`–`FS2.txt`, `TS1.txt`–`TS4.txt`, `VS1.txt`, `CE.txt`, `CP.txt`, `SE.txt`)
- **1 target annotation file** (`profile.txt`)
- **2 documentation files** (`description.txt`, `documentation.txt`)

### Cycle Structure & Time Intervals

- Every file contains **2,205 rows**, where each row represents one **60-second constant load working cycle** of the hydraulic test rig (primary working circuit + secondary cooling-filtration circuit).
- Columns within each sensor file represent consecutive samples inside that 60-second cycle at the sensor's native sampling rate:
  - **100 Hz (10 ms interval, 6,000 samples/cycle)**: 7 sensors (`PS1`–`PS6`, `EPS1`) -> `42,000` raw attributes/cycle
  - **10 Hz (100 ms interval, 600 samples/cycle)**: 2 sensors (`FS1`, `FS2`) -> `1,200` raw attributes/cycle
  - **1 Hz (1,000 ms interval, 60 samples/cycle)**: 8 sensors (`TS1`–`TS4`, `VS1`, `CE`, `CP`, `SE`) -> `480` raw attributes/cycle
- **Total raw attributes per cycle**: **43,680** across all 17 sensors.
- Sequential rows in `profile.txt` form **194 contiguous operating-condition blocks** (out of **144 unique condition tuples** across the 4 component states), averaging ~11.4 consecutive cycles per block.

---

## 3. Sensor Descriptions & Observed Descriptive Statistics

All statistics below were computed directly across all `2,205` cycles in `ml/data/raw/`:

| Sensor | Physical Quantity | Unit | Rate | Samples/Cycle | Global Mean | Global Std | Min | Max | Global RMS |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `PS1` | Pressure | bar | 100 Hz | 6,000 | 160.4853 | 16.1333 | 133.1300 | 191.9200 | 161.2942 |
| `PS2` | Pressure | bar | 100 Hz | 6,000 | 109.3799 | 48.1032 | 0.0000 | 167.7700 | 119.4901 |
| `PS3` | Pressure | bar | 100 Hz | 6,000 | 1.7532 | 0.9347 | 0.0000 | 18.8280 | 1.9868 |
| `PS4` | Pressure | bar | 100 Hz | 6,000 | 2.6003 | 4.2976 | 0.0000 | 10.2660 | 5.0230 |
| `PS5` | Pressure | bar | 100 Hz | 6,000 | 9.1633 | 0.5766 | 8.3180 | 10.0410 | 9.1814 |
| `PS6` | Pressure | bar | 100 Hz | 6,000 | 9.0794 | 0.5499 | 8.2680 | 9.9100 | 9.0960 |
| `EPS1` | Motor power | W | 100 Hz | 6,000 | 2495.5092 | 218.2222 | 2097.8000 | 2995.2000 | 2505.0324 |
| `FS1` | Volume flow | l/min | 10 Hz | 600 | 6.1985 | 3.2138 | 0.0000 | 20.4790 | 6.9822 |
| `FS2` | Volume flow | l/min | 10 Hz | 600 | 9.6495 | 0.4495 | 8.7640 | 10.4530 | 9.6599 |
| `TS1` | Temperature | °C | 1 Hz | 60 | 45.4246 | 7.9925 | 34.9840 | 58.2070 | 46.1224 |
| `TS2` | Temperature | °C | 1 Hz | 60 | 50.3660 | 7.3956 | 40.7070 | 62.1760 | 50.9061 |
| `TS3` | Temperature | °C | 1 Hz | 60 | 47.6621 | 7.4506 | 38.1450 | 59.5390 | 48.2409 |
| `TS4` | Temperature | °C | 1 Hz | 60 | 40.7357 | 8.1063 | 30.3550 | 53.1450 | 41.5344 |
| `VS1` | Vibration | mm/s | 1 Hz | 60 | 0.6133 | 0.0805 | 0.4830 | 2.5460 | 0.6186 |
| `CE` | Cooling efficiency (virtual) | % | 1 Hz | 60 | 31.2991 | 11.5779 | 17.0420 | 48.7770 | 33.3718 |
| `CP` | Cooling power (virtual) | kW | 1 Hz | 60 | 1.8084 | 0.2793 | 1.0160 | 2.9090 | 1.8298 |
| `SE` | Efficiency factor | % | 1 Hz | 60 | 55.2879 | 25.6422 | 0.0000 | 100.6000 | 60.9448 |

---

## 4. Target Labels (`profile.txt`, 2,205 × 5)

Each cycle has 5 integer condition/state labels:

1. **`cooler_condition` (%)**:
   - `3` (close to total failure): **732** cycles
   - `20` (reduced efficiency): **732** cycles
   - `100` (full efficiency): **741** cycles
2. **`valve_condition` (%)**:
   - `73` (close to total failure): **360** cycles
   - `80` (severe lag): **360** cycles
   - `90` (small lag): **360** cycles
   - `100` (optimal switching behavior): **1,125** cycles
3. **`internal_pump_leakage`**:
   - `0` (no leakage): **1,221** cycles
   - `1` (weak leakage): **492** cycles
   - `2` (severe leakage): **492** cycles
4. **`hydraulic_accumulator` (bar)**:
   - `90` (close to total failure): **808** cycles
   - `100` (severely reduced pressure): **399** cycles
   - `115` (slightly reduced pressure): **399** cycles
   - `130` (optimal pressure): **599** cycles
5. **`stable_flag`**:
   - `0` (conditions were stable): **1,449** cycles
   - `1` (static conditions might not have been reached yet): **756** cycles

### Relationship Between Sensors and Condition Labels

Observed Pearson correlations and group means between cycle-level sensor means and targets:

- **Internal pump leakage (`0 -> 1 -> 2`)**:
  - Physically consistent degradation signature:
    - `SE_mean` drops: `59.1588%` -> `51.4675%` -> `49.5019%` (`r = -0.4692`)
    - `FS1_mean` drops: `6.6027` -> `5.7873` -> `5.6069 l/min` (`r = -0.4217`)
    - `PS3_mean` drops: `1.8358` -> `1.6707` -> `1.6308 bar` (`r = -0.3551`)
    - `EPS1_mean` increases: `2467.50` -> `2519.31` -> `2541.23 W` (`r = +0.4263`)
    - `VS1_mean` rises slightly: `0.6048` -> `0.6211` -> `0.6267 mm/s` (`r = +0.1563`)
- **Cooler condition (`3 / 20 / 100`)**:
  - Strongly linear with `CE_mean` (`r = +0.9919`), `CP_mean` (`r = +0.9562`), `PS6_mean` (`r = +0.9503`), `PS5_mean` (`r = +0.9500`), and `TS1`–`TS4` (`r = -0.9064` to `-0.9226`).
- **Valve condition & Hydraulic accumulator**:
  - Weak linear correlations with single-sensor cycle means (`|r| <= 0.24`), indicating transient/within-cycle dynamic switching features (e.g., `std`, `min`, `max`, `range`, phase peaks) are needed rather than cycle averages alone.
- **Stable flag Interaction with Pump Leakage**:
  - Among `internal_pump_leakage = 0` cycles (`1,221`), **`732` (60.0%) have `stable_flag = 1`**, whereas among leakage classes `1` and `2` (`492` each), only **`12` cycles each (2.4%) have `stable_flag = 1`**. Evaluation must verify performance on steady-state cycles as well as overall cycles so models do not merely exploit warm-up indicators.

---

## 5. Data Quality Findings

1. **Missing, Infinite, and Negative Values**:
   - **0 `NaN`**, **0 `Inf`**, and **0 negative** values across all 17 sensor files and `profile.txt`.
2. **Exact Zero Values & Constant Cycles**:
   - `PS2` (`1,774,044` zeros), `PS3` (`1,916,771` zeros), `FS1` (`74,714` zeros), and `SE` (`17,640` zeros) contain zeros during unpressurized/idle phases of the 60 s load cycle (`0` constant cycles).
   - **`PS4` has `8,821,451` zero samples and `1,238` completely constant-zero cycles (`std == 0`, `mean == 0`, `1,237` duplicate zero rows)**. Cross-tabulation shows all `741` cycles with `cooler_condition = 100` have non-zero `PS4`, whereas `578` of `732` cycles at `cooler_condition = 3` and `660` of `732` cycles at `cooler_condition = 20` remain at `0.0`.
3. **Out-of-Nominal Bounds**:
   - `SE` (efficiency factor in %) exceeds `100.0` in **8 individual samples** (up to `100.60%`), attributable to sensor/virtual-efficiency calculation noise.
4. **Duplicate Rows**:
   - `profile.txt` has `2,025` repeated label rows because the 144 unique component state combinations are repeated across multiple 60 s cycles (forming 194 contiguous blocks).
   - No sensor file has duplicate rows except `PS4` (`1,237` duplicate all-zero cycles).

---

## 6. Feature Engineering Feasibility Analysis

We evaluated whether all 17 sensors support extracting **Mean**, **Standard Deviation**, **Minimum**, **Maximum**, **Root Mean Square (RMS)**, and **Signal Variation**:

| Feature | Feasibility Across All 17 Sensors | Engineering Notes & Caveats |
| :--- | :--- | :--- |
| **Mean** | Yes (`2,205` cycles) | Well-defined everywhere. `PS4_mean = 0.0` on `1,238` cycles. |
| **Std** | Yes (`2,205` cycles) | Well-defined everywhere. Equals `0.0` on `1,238` `PS4` cycles; small (`0.008–1.430`) on slow 1 Hz thermal/cooling sensors (`TS1`–`TS4`, `CP`). |
| **Minimum** | Yes (`2,205` cycles) | Well-defined; equals `0.0` for `PS2`, `PS3`, `PS4`, `FS1`, `SE` during idle/unpressurized cycle segments. |
| **Maximum** | Yes (`2,205` cycles) | Well-defined; captures peak switching spikes in 100 Hz/10 Hz signals (`PS1`, `PS2`, `PS3`, `EPS1`, `FS1`). |
| **RMS** | Yes (`2,205` cycles) | Well-defined; for nearly steady positive sensors (`TS1`–`TS4`, `PS5`, `PS6`, `FS2`), `RMS ≈ Mean`. Provides distinct signal energy on pulsed sensors (`PS2`, `PS3`, `PS4`, `EPS1`, `FS1`, `SE`). |
| **Signal Variation (`range` & guarded `cv`)** | Conditional caveat for `cv` | **Peak-to-peak `range = max - min`** and **`std`** are valid on all 17 sensors. **Coefficient of Variation (`cv = std / mean`) is undefined (`0 / 0`) on `1,238` `PS4` cycles where `mean == 0`**. `preprocessing.py` implements zero-guarded `cv` (`0.0` when `|mean| <= 1e-9`) alongside `range`. |

---

## 7. Potential ML Tasks & Day 2 Recommendation

### Potential ML Tasks
1. **Multi-class Internal Pump Leakage Classification (`internal_pump_leakage`: 0, 1, 2)**
2. **Multi-class Cooler Condition Classification (`cooler_condition`: 3, 20, 100)**
3. **Multi-class Valve Condition Classification (`valve_condition`: 73, 80, 90, 100)**
4. **Multi-class Hydraulic Accumulator Classification (`hydraulic_accumulator`: 90, 100, 115, 130)**
5. **Derived Binary Fault Screening** (healthy vs. degraded per component) or **Component Health Score** derived from calibrated failure probabilities.

### Recommended Primary Task for Day 2: **3-Class Internal Pump Leakage Classification (`internal_pump_leakage`: 0 = Healthy / No Leakage, 1 = Weak Leakage, 2 = Severe Leakage)**

**Why this is the most appropriate primary task for AEGIS:**
1. **Direct Domain Alignment**: AEGIS targets industrial pumps and hydraulic systems. Internal pump leakage directly models progressive pump degradation (`0 -> 1 -> 2`), mapping naturally to asset health scoring, maintenance prioritization, and staged alerts (Warning for Weak Leakage `1`, Critical for Severe Leakage `2`).
2. **Non-Trivial Yet Physically Explainable**: Unlike `cooler_condition` (where `CE` alone has `r = 0.9919`, making it near-trivial), pump leakage requires combining multiple physical signals (`SE`, `FS1`, `EPS1`, `PS1`–`PS3`, `VS1`), giving SHAP explanations genuine diagnostic value for maintenance engineers.
3. **Balanced Severity Representation**: Contains `1,221` healthy cycles, `492` weak-leakage cycles, and `492` severe-leakage cycles — sufficient sample counts across all three severity grades for stratified block-grouped training and evaluation.

---

## 8. Preprocessing Decisions & Limitations

### Preprocessing Decisions (`ml/preprocessing.py`)
- **Raw Data Immutability**: Original `.txt` files remain untouched in `ml/data/raw/`; processed artifacts are written separately to `ml/data/processed/`.
- **Cycle-Level Feature Matrix**: Extracted `7` statistical descriptors (`mean`, `std`, `min`, `max`, `rms`, `range`, zero-guarded `cv`) × `17` sensors = **119 features** across `2,205` cycles (`cycle_features.csv`).
- **Leakage-Free Splitting**: Grouped adjacent cycles into **194 contiguous operating-condition blocks (`block_id`)** and applied `StratifiedGroupKFold(n_splits=5, group=block_id)` on `internal_pump_leakage`:
  - **Train split (`train.csv`)**: `1,762` rows (`79.91%`), `167` blocks (`{0: 978, 1: 392, 2: 392}`)
  - **Test split (`test.csv`)**: `443` rows (`20.09%`), `27` blocks (`{0: 243, 1: 100, 2: 100}`)
  - **Block overlap**: `0` shared blocks between train and test.
- **Leakage-Free Scaling**: `StandardScaler` is fit **strictly on `train.csv` features** (`feature_scaler.joblib`), then applied to `train_scaled.csv` and `test_scaled.csv`.

### Documented Limitations
1. **Experimental Test-Rig Data**: Collected on a single hydraulic test rig under controlled 60 s load cycles; field pumps with varying speeds/loads will require domain calibration.
2. **Discrete Severity Grades**: Component degradation was stepped across discrete test configurations (`0, 1, 2`) rather than continuous run-to-failure Remaining Useful Life (RUL) trajectories.
3. **Transient Warm-Up Correlation**: `stable_flag = 1` occurs predominantly during `internal_pump_leakage = 0` (`732` of `756` unstable cycles); Day 2 evaluation should report metrics both overall and on the `stable_flag = 0` subset to confirm generalization.
4. **Cycle-Window Features Only**: Summary statistics over the full 60 s cycle lose sub-cycle phase timing (e.g., valve switching lag inside specific sub-intervals), which would matter more if valve/accumulator classification is added later.
