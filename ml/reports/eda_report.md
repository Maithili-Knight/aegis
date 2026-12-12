# AEGIS Modeling EDA & Feature Selection Audit

**Target Variable:** `internal_pump_leakage` (`0`: No leakage, `1`: Weak leakage, `2`: Severe leakage)  
**Leakage Discipline:** Train/test grouping and class stratification were verified across `train.csv` and `test.csv`, while **all feature statistics, correlation rankings, redundancy pruning, `stable_flag` diagnostics, and `PS4` checks were computed strictly on `train.csv` (`n = 1,762`)**. `test.csv` (`n = 443`) was never used for feature selection.

---

## 1. Dataset & Split Integrity Verification

Inspection of `ml/data/raw/` (`20` files) and `ml/data/processed/`:

| Check | Observed Result |
| :--- | :--- |
| Full feature table (`cycle_features.csv`) | `(2205, 126)` — `cycle_id`, `block_id`, `119` features, `5` targets |
| Train split (`train.csv`) | `(1762, 126)` (`79.91%`), `167` contiguous `block_id` groups |
| Test split (`test.csv`) | `(443, 126)` (`20.09%`), `27` contiguous `block_id` groups |
| Column schema alignment | Exact match across `cycle_features.csv`, `train.csv`, `test.csv` |
| Missing values (`NaN` / nulls) | `0` in full, train, and test |
| Overlapping `cycle_id` / `block_id` | `0` overlapping cycles, **`0` overlapping blocks** |
| Union of train + test cycles | `2,205` (`100%` coverage) |
| Scaler fit integrity (`train_scaled` vs `test_scaled`) | `train_scaled` max `|mean| = 1.21e-14`; `test_scaled` max `|mean| = 1.2073` (confirming scaler fit strictly on `train.csv`) |

---

## 2. Class Distribution & `stable_flag` Warm-Up Analysis

### Target Class Distribution (`internal_pump_leakage`)

| Split | Class `0` (No Leakage) | Class `1` (Weak Leakage) | Class `2` (Severe Leakage) | Total |
| :--- | ---: | ---: | ---: | ---: |
| **Full** | `1,221` (`55.37%`) | `492` (`22.31%`) | `492` (`22.31%`) | `2,205` |
| **Train** | `978` (`55.51%`) | `392` (`22.25%`) | `392` (`22.25%`) | `1,762` |
| **Test** | `243` (`54.85%`) | `100` (`22.57%`) | `100` (`22.57%`) | `443` |

### `stable_flag` Interaction (`train.csv` only)

| `internal_pump_leakage` | `stable_flag = 0` (Steady State) | `stable_flag = 1` (Warm-Up / Unstable) | Total |
| :--- | ---: | ---: | ---: |
| `0` (No leakage) | `469` | `509` | `978` |
| `1` (Weak leakage) | `380` | `12` | `392` |
| `2` (Severe leakage) | `380` | `12` | `392` |
| **Total** | **`1,229` (`69.75%`)** | **`533` (`30.25%`)** | **`1,762`** |

**Key Implication:**
- `509 / 533` (`95.50%`) of warm-up (`stable_flag = 1`) training cycles belong to class `0`.
- `stable_flag` **must not** be included as a model input feature; furthermore, Day 2 model evaluation should report metrics **both overall and on the `stable_flag == 0` steady-state subset** so we verify the classifier learns physical leakage behavior rather than warm-up shortcuts.

![Class Distribution and Stable Flag](figures/01_class_distribution_and_stable_flag.png)

---

## 3. Feature Correlations & Signal Analysis (Train Only)

Top features by rank correlation (`|Spearman r|`) with `internal_pump_leakage` in `train.csv`, compared against steady-state (`stable_flag == 0`) correlation:

| Feature | Train `|Pearson r|` | Train `|Spearman r|` | Steady-State `|Spearman r|` | Physical Interpretation |
| :--- | ---: | ---: | ---: | :--- |
| `SE_rms` | `0.4978` | `0.8476` | `0.8273` | Pump efficiency factor drops sharply under internal leakage |
| `FS1_rms` | `0.4413` | `0.8430` | `0.8154` | Net working-circuit volume flow drops as oil bypasses internally |
| `FS1_mean` | `0.4018` | `0.8420` | `0.8132` | Mean cycle volume flow drops consistently across leakage grades |
| `SE_std` | `0.0148` | `0.5120` | `0.5488` | Within-cycle efficiency variability shifts during leakage |
| `EPS1_rms` | `0.3808` | `0.4718` | `0.4932` | Electric motor power increases to sustain system pressure |
| `SE_max` | `0.0176` | `0.4535` | `0.5175` | Peak cycle efficiency declines with severity |
| `FS1_std` | `0.0927` | `0.4420` | `0.5120` | Flow oscillation changes across load phases |
| `PS3_rms` | `0.3623` | `0.4244` | `0.3366` | Return/low-pressure line drops under leakage |
| `PS1_max` | `0.3867` | `0.3804` | `0.2823` | Peak high-pressure line level shifts |
| `PS2_cv` | `0.3576` | `0.3737` | `0.1099` | Relative pressure variation (partially warm-up sensitive: `r_stable = -0.5969`) |

Notice why non-linear / rank relationships matter: `SE_rms` has `|Pearson| = 0.4978` yet `|Spearman| = 0.8476`, and `FS1_rms` has `|Pearson| = 0.4413` yet `|Spearman| = 0.8430`, confirming strong **monotonic non-linear separation** across `{0, 1, 2}` that favors tree ensembles (Random Forest, Gradient Boosting) or non-linear models over plain linear classifiers.

![Top Sensor Boxplots](figures/02_top_sensor_boxplots_by_leakage.png)

![Top Feature Correlations](figures/03_top_feature_correlations.png)

---

## 4. Constant, Quasi-Constant, Redundant & Misleading Features (Train Only)

Full per-feature audit is recorded in [feature_summary.csv](feature_summary.csv) (`119` rows).

### A. Constant & Quasi-Constant Features (`4` features — Drop)
- **`PS2_min`** (`std = 0.0`, `100%` zeros in train) -> `DROP_CONSTANT`
- **`PS3_min`** (`std = 0.0`, `100%` zeros in train) -> `DROP_CONSTANT`
- **`SE_min`** (`std = 0.0`, `100%` zeros in train) -> `DROP_CONSTANT`
- **`FS1_min`** (`std = 2.4e-05`, `99.94%` zeros in train) -> `DROP_QUASI_CONSTANT`

### B. Exact & Near-Exact Redundant Features (`54` features — `|r| >= 0.99` in Train)
Greedy redundancy pruning on `train.csv` (`|r| >= 0.99`, retaining the representative with higher `|Spearman r|` with `internal_pump_leakage`) flagged **54** redundant features driven by three structural patterns:
1. **`*_max` == `*_range` (`r = 1.00000`)**: Whenever a channel's cycle minimum is always `0.0` (`PS2`, `PS3`, `SE`, and `FS1`), `max - min == max`.
2. **`*_mean` ≈ `*_rms` (`r >= 0.9999`)**: Slow, strictly positive 1 Hz channels (`TS1`–`TS4`, `CE`, `CP`, `FS2`, `PS5`, `PS6`) have tiny within-cycle variance, making `mean`, `rms`, `min`, and `max` nearly identical.
3. **Cross-Sensor Collinearity**: `PS5` and `PS6` (`r = 0.99999`) and `TS1`–`TS4` share the cooling/oil-tank thermal trajectory (`r >= 0.999` with `cooler_condition`). Additionally, `SE_rms` and `FS1_rms` correlate at `>= 0.99` because `SE` is derived from hydraulic vs. motor power (`FS1_mean` remains non-redundant at `< 0.99`).

![Feature Redundancy Heatmap](figures/04_correlation_redundancy_heatmap.png)

### C. Potentially Misleading / Confounded Features
1. **Cooling-Circuit Confounders**: `PS5_*`, `PS6_*`, `TS1`–`TS4`, `CE_*`, `CP_*`, `FS2_*` correlate strongly with `cooler_condition` (`|Spearman r| = 0.86–0.94`) and weakly with steady-state `internal_pump_leakage` (`|Spearman r| <= 0.21`). Including them is safe for multi-condition test-rig monitoring only if models do not overfit to specific `(cooler, pump)` block pairings, and SHAP explanations should prioritize direct pump-circuit signals (`SE`, `FS1`, `EPS1`, `PS1`–`PS3`, `VS1`).
2. **Warm-up Sensitive Ratios**: `FS1_cv` (`Spearman with stable_flag = -0.7110`) and `PS2_cv` (`-0.5969`) drop sharply in correlation under `stable_flag == 0` (`FS1_cv`: `0.5494 -> 0.2764`; `PS2_cv`: `0.3737 -> 0.1099`).

---

## 5. `PS4` Zero-Value Behavior Investigation (Train Only)

- In `train.csv`, **`888 / 1,762` (`50.40%`)** cycles have `PS4` identically `0.0` across all 6,000 samples (`PS4_min` is `0.0` in `64.59%` of cycles).
- **Relationship with `cooler_condition` (train):**
  - `cooler_condition = 100`: `0 / 691` (`0.0%`) zero cycles (always active).
  - `cooler_condition = 20`: `588 / 650` (`90.46%`) zero cycles.
  - `cooler_condition = 3`: `300 / 421` (`71.26%`) zero cycles.
- **Relationship with `internal_pump_leakage` (train):**
  - Nearly uniform across classes: `511 / 978` (`52.25%`) class `0`, `189 / 392` (`48.21%`) class `1`, `188 / 392` (`47.96%`) class `2` (`|Spearman r| <= 0.089`).
- **Numerical Instability in `PS4_cv`:** Cycles with near-zero `PS4_mean` cause `std / mean` to spike up to **`77.453`**, creating severe scale distortion for linear models and distance-based learners.

![PS4 Zero Behavior](figures/05_ps4_zero_behavior.png)

---

## 6. Recommended Feature Set for Day 2 Training

From the `119` engineered features audited in [feature_summary.csv](feature_summary.csv):

| Category | Count | Action |
| :--- | ---: | :--- |
| `DROP_CONSTANT` (`PS2_min`, `PS3_min`, `SE_min`) | `3` | Exclude |
| `DROP_QUASI_CONSTANT` (`FS1_min`) | `1` | Exclude |
| `REVIEW_PS4_ZERO_INFLATED` (`PS4_max`, `PS4_rms`, `PS4_min`, `PS4_std`, `PS4_range`, `PS4_cv`) + redundant `PS4_mean` | `7` | Exclude (`PS4` tracks cooler state, not pump leakage, and `PS4_cv` spikes to `77.45`) |
| `DROP_REDUNDANT` (`|r| >= 0.99` in `train.csv`) | `54` | Exclude collinear duplicates (includes `PS4_mean` above, `53` non-PS4 duplicates) |
| **`KEEP` (Recommended Primary Feature Set)** | **`55`** | **Use for baseline & tree-ensemble training** |

### Recommendation Summary
1. **Primary Training Feature Set (`55` `KEEP` features in `ml/reports/feature_summary.csv`)**:
   - Excludes `cycle_id`, `block_id`, all 5 target/flag columns (`stable_flag`, `cooler_condition`, `valve_condition`, `hydraulic_accumulator`, `internal_pump_leakage`), all `4` constant/quasi-constant features, all `7` `PS4_*` zero-inflated features, and `53` non-PS4 collinear duplicates (`|r| >= 0.99`).
   - Preserves clean, distinct features across primary pump signals (`SE_rms`, `SE_std`, `SE_max`, `FS1_mean`, `FS1_std`, `FS1_max`, `EPS1_rms`, `EPS1_max`, `EPS1_range`, `PS1_max`, `PS1_min`, `PS1_std`, `PS1_cv`, `PS2_mean`, `PS2_std`, `PS2_max`, `PS2_cv`, `PS3_rms`, `PS3_std`, `PS3_max`, `PS3_cv`, `VS1_mean`, `VS1_min`, `VS1_max`, `VS1_range`, `VS1_cv`) plus non-collinear thermal/cooling descriptors (`CE_*`, `CP_*`, `TS*`, `PS5_*`, `PS6_*`, `FS2_*`).
   - Benefits both linear models (no singular/collinear matrices) and **SHAP explainability** (attribution mass is not diluted across `1.00`-correlated copies like `SE_max` vs `SE_range` or `TS1_mean` vs `TS1_rms`).
2. **Day 2 Ablation Check (via inner `StratifiedGroupKFold` CV on `train.csv` only)**:
   - Compare the `55`-feature `KEEP` set against a **Pump-Circuit Physical Subset (`26` features from `SE`, `FS1`, `EPS1`, `PS1`–`PS3`, `VS1`)** to confirm whether excluding cooling-loop features improves generalization on `stable_flag == 0` cycles and sharpens SHAP pump diagnostics.
