# AEGIS SHAP Explainability Report

**Explained Model:** `HistGradientBoostingClassifier` (`v1.0.0`, `ml/models/v1.0.0/hist_gradient_boosting.joblib`)  
**Explainer:** `shap.TreeExplainer` (SHAP `0.54.1`) operating on the `55` unscaled physical features selected by `PumpLeakageFeatureSelector`  
**Global Importance Scope:** Computed strictly on `ml/data/processed/train.csv` (`n = 1,762`)  
**Local Validation Scope:** Individual predictions validated on held-out `ml/data/processed/test.csv` cycles across all three leakage classes (`0`, `1`, `2`)

---

## 1. Global Feature Importance (`ml/reports/feature_importance.csv`)

Without forcing any sensor group, `TreeExplainer` naturally ranked hydraulic pump flow, efficiency, motor power, vibration, and primary pressure channels at the top of all `55` features:

| Rank | Feature | Physical Quantity | Mean `|SHAP|` Overall | Class `0` (Healthy) | Class `1` (Weak) | Class `2` (Severe) |
| ---: | :--- | :--- | ---: | ---: | ---: | ---: |
| 1 | `FS1_mean` | Primary Volume Flow cycle mean (l/min) | `3.1609` | `4.6957` | `2.8195` | `1.9676` |
| 2 | `SE_rms` | Pump Efficiency Factor cycle RMS (%) | `1.9637` | `2.0841` | `0.7374` | **`3.0696`** |
| 3 | `EPS1_max` | Electric Motor Power cycle max (W) | `0.5673` | `0.0095` | `0.5833` | `1.1091` |
| 4 | `SE_std` | Pump Efficiency Factor cycle std (%) | `0.4769` | `0.2224` | `0.7940` | `0.4143` |
| 5 | `VS1_range` | Pump Vibration cycle range (mm/s) | `0.1824` | `0.5290` | `0.0163` | `0.0018` |
| 6 | `VS1_max` | Pump Vibration cycle max (mm/s) | `0.1641` | `0.0461` | `0.4121` | `0.0340` |
| 7 | `PS1_max` | Primary Circuit Pressure 1 cycle max (bar) | `0.1306` | `0.0692` | `0.2061` | `0.1164` |
| 8 | `PS2_cv` | Primary Circuit Pressure 2 cycle CV (bar) | `0.0897` | `0.0000` | `0.2247` | `0.0445` |
| 9 | `PS1_min` | Primary Circuit Pressure 1 cycle min (bar) | `0.0627` | `0.0203` | `0.0275` | `0.1403` |
| 10 | `FS1_std` | Primary Volume Flow cycle std (l/min) | `0.0598` | `0.0284` | `0.0497` | `0.1014` |

**Notable Sensor Findings (`SE`, `FS1`, `EPS1`, `VS1`, `PS3`):**
- **`FS1`, `SE`, `EPS1`, and `VS1`** account for the top `6` global SHAP rankings (`mean |SHAP|` `0.164` to `3.161` log-odds).
- **`PS3`** (return/low-side pressure) appears naturally lower in global average importance: `PS3_std` ranks #15 (`0.0470`), `PS3_max` ranks #17 (`0.0370`), `PS3_cv` ranks #21 (`0.0278`), and `PS3_rms` ranks #24 (`0.0150`), contributing selectively on specific operating regimes (e.g. `PS3_max` counteracting `cycle_id=211`).
- Non-pump thermal/cooling descriptors (`TS4_mean` #13, `PS6_cv` #14, `CP_rms` #18) also carry secondary weight (`~0.036–0.052`) reflecting coupled rig operating conditions.

![SHAP Summary Plot](shap_summary.png)

---

## 2. Local Explanations Across All Three Leakage Classes (`explain_prediction`)

`explain_prediction(input_features)` runs the fitted pipeline and `TreeExplainer` to return top positive and negative log-odds contributions alongside a human-readable diagnostic summary.

### Class 0 — No Leakage (`cycle_id = 303`, `block_id = 13`, Predicted Probability `100.0%`)
- **Base Log-Odds**: `1.013` -> **Output Log-Odds**: `7.876`
- **Top Positive (Supporting) Contributions**:
  - `FS1_mean = 6.576 l/min` (`+4.566`)
  - `SE_rms = 64.431%` (`+1.336`)
  - `VS1_cv = 0.103 mm/s` (`+0.276`)
  - `VS1_max = 0.870 mm/s` (`+0.233`)

![Waterfall Class 0](figures/shap_waterfall_class_0.png)

### Class 1 — Weak Leakage (`cycle_id = 272`, `block_id = 9`, Predicted Probability `100.0%`; also verified on `cycle_id = 395` at `99.5%`)
- For `cycle_id = 272`:
  - **Top Positive Contributions**: `SE_rms = 62.342%` (`+3.265`), `FS1_mean = 6.374 l/min` (`+2.987`), `SE_std = 22.939%` (`+1.745`)
  - **Negative (Counteracting) Contributions**: `PS1_max = 190.260 bar` (`-0.210`), `PS1_std = 15.210 bar` (`-0.173`), `PS2_cv = 0.433` (`-0.165`)
- For `cycle_id = 395`:
  - **Top Positive Contributions**: `EPS1_max = 2841.400 W` (`+2.174`), `FS1_mean = 2.079 l/min` (`+1.868`), `PS1_max = 189.880 bar` (`+1.106`)

![Waterfall Class 1](figures/shap_waterfall_class_1.png)

### Class 2 — Severe Leakage (`cycle_id = 211`, `block_id = 2`, Predicted Probability `100.0%`)
- **Base Log-Odds**: `-4.291` -> **Output Log-Odds**: `7.873`
- **Top Positive (Supporting) Contributions**:
  - `SE_rms = 37.811%` (`+6.434`)
  - `FS1_mean = 3.019 l/min` (`+3.513`)
  - `EPS1_max = 2875.000 W` (`+1.465`)
  - `PS1_min = 140.230 bar` (`+0.879`)
  - `EPS1_rms = 2689.894 W` (`+0.267`)
- **Negative (Counteracting) Contributions**:
  - `SE_std = 26.341%` (`-0.361`)
  - `PS3_max = 11.617 bar` (`-0.204`)
  - `VS1_cv = 0.097` (`-0.156`)

![Waterfall Class 2](figures/shap_waterfall_class_2.png)

---

## 3. Limitations of the Model & SHAP Implementation

1. **Association, Not Causation**: SHAP values decompose the `HistGradientBoostingClassifier`'s learned decision function (log-odds margin relative to training baseline). High SHAP attribution indicates statistical association with model output under the training distribution — **not physical root-cause proof**.
2. **Feature-Correlation Attribution Sharing**: Even after `|r| >= 0.99` deduplication (`119 -> 55` features), physically coupled variables remain correlated (`SE_rms` and `FS1_mean`, `PS1_max` and `EPS1_max`). `TreeExplainer` splits credit along tree paths rather than across true independent causal factors.
3. **Log-Odds Scale vs. Probability Scale**: `TreeExplainer` returns additive contributions in raw log-odds (`margin`) space for multi-class `HistGradientBoostingClassifier`. A `+2.0` log-odds shift matters far more near a `50%` decision boundary than at `99.99%` confidence.
4. **Cold-Start / Raw Ingestion Gap**: `ml/explain.py` requires the `119` cycle-level statistical features (`mean`, `std`, `min`, `max`, `rms`, `range`, `cv`). When integrating into the backend API on Day 2/3, single instantaneous readings from `/api/sensors/ingest` must be aggregated over a rolling window (or paired with cycle statistics) before computing `explain_prediction()`.
5. **Unseen Regime Errors**: As found in `evaluation_report.md`, on ambiguous superimposed-fault blocks like `block_id = 70`, SHAP will faithfully explain why the model predicted Weak Leakage (`1`) instead of Severe (`2`), even though the true label is `2` — explainability does not fix model blind spots.
