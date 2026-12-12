# AEGIS Modeling Preprocessing & Feature Pipeline Report

## 1. Objective & Pipeline Overview

[preprocessing_pipeline.py](../../ml/preprocessing_pipeline.py) implements a scikit-learn compatible, strictly leakage-free preprocessing workflow for 3-class `internal_pump_leakage` (`0`: No leakage, `1`: Weak leakage, `2`: Severe leakage) classification, preserving the existing block-grouped split (`train.csv`: `1,762` rows / `167` blocks; `test.csv`: `443` rows / `27` blocks; `0` overlapping blocks or cycles).

---

## 2. Verification of the 119 Engineered Features

Before any transformation, `verify_engineered_features()` validates:
1. All `17 sensors × 7 descriptors = 119` expected columns (`mean`, `std`, `min`, `max`, `rms`, `range`, zero-guarded `cv`) are present and finite.
2. Mathematical invariants hold across every sensor and cycle in both `train.csv` and `test.csv`:
   - `min <= mean <= max`
   - `range == max - min`
   - `rms >= |mean|`
   - `std >= 0` and `cv >= 0`
3. Spot-verification against `ml/data/raw/*.txt` confirmed exact numerical equivalence (`atol=1e-9`).

---

## 3. Anti-Leakage & Identifier Safeguards

- **Identifier & Target Exclusion**: `extract_model_inputs()` strips `cycle_id`, `block_id`, and all `5` target/flag columns (`cooler_condition`, `valve_condition`, `internal_pump_leakage`, `hydraulic_accumulator`, `stable_flag`) from `X`.
- **Hard Guardrail in `PumpLeakageFeatureSelector`**: `.fit()` and `.transform()` raise `ValueError` if any column in `FORBIDDEN_FEATURE_COLUMNS` appears inside `X`.
- **`stable_flag` Preservation**: `stable_flag` is never used as a predictive feature (`95.50%` of `stable_flag == 1` rows in `train.csv` are class `0`), but is preserved alongside `cycle_id`, `block_id`, and `internal_pump_leakage` in `y_train_meta.csv` and `y_test_meta.csv` for steady-state (`stable_flag == 0`) model evaluation.
- **Train-Only Fitting**: `SimpleImputer(strategy="median")`, constant/quasi-constant detection, Spearman ranking, `|r| >= 0.99` deduplication, and `StandardScaler` are all fitted **strictly on `train.csv`**.

---

## 4. Documented Feature Removals (`119` -> `55` Selected Features)

All removal counts below are recorded in `ml/data/processed/pipeline_audit.json`:

| Removal Category | Count | Features Removed | Justification |
| :--- | ---: | :--- | :--- |
| **`DROP_CONSTANT`** | `3` | `PS2_min`, `PS3_min`, `SE_min` | Exact `0.0` across 100% of `train.csv` (`std = 0.0`). |
| **`DROP_QUASI_CONSTANT`** | `1` | `FS1_min` | Exact `0.0` in `99.94%` of `train.csv` (`std = 2.38e-05`). |
| **`DROP_PS4_ZERO_INFLATED`** | `7` | `PS4_mean`, `PS4_std`, `PS4_min`, `PS4_max`, `PS4_rms`, `PS4_range`, `PS4_cv` | `PS4` is identically `0.0` in `50.40%` (`888/1,762`) of training cycles (`PS4_min` `64.59%` zero), tracks `cooler_condition` rather than pump leakage, and `PS4_cv` spikes to `77.45` on near-zero means. (`drop_ps4=False` remains configurable for experiments.) |
| **`DROP_REDUNDANT`** | `53` | Collinear duplicates (`|r| >= 0.99` in `train.csv`, e.g., `SE_mean`, `FS1_rms`, `FS1_cv`, `EPS1_mean`, `SE_range`, `PS3_mean`, `PS2_range`, `SE_cv`, `FS1_range`, `EPS1_std`, `EPS1_min`, `CP_*`, `TS1_*`–`TS3_*`, `PS5`/`PS6` means, `FS2` means, `VS1_rms`, `VS1_std`) | Greedy deduplication on `train.csv` retains the representative with stronger training Spearman correlation with `internal_pump_leakage` (`SE_rms`, `TS4_mean`, `EPS1_rms`, `PS3_rms`, `PS2_max`, `FS1_max`, `CE_rms`, `CP_rms`, etc.) so linear models remain well-conditioned and SHAP attributions are not diluted across duplicates. |
| **Kept (`selected_features_`)** | **`55`** | See `pipeline_audit.json` | Clean, finite, non-redundant features across all informative hydraulic pump & thermal variation channels. |

---

## 5. Transformations & Model Compatibility

1. **Infinite & Missing Value Handling**:
   - `sanitize_infinite_values()` converts `+inf` / `-inf` to `NaN` prior to imputation.
   - `SimpleImputer(strategy="median")` fits medians on `train.csv` and applies them consistently to `test.csv` / live inference inputs.
2. **Tree-Based Pipeline (`build_tree_preprocessing_pipeline`)**:
   - Outputs `X_train_tree.csv` `(1762, 55)` and `X_test_tree.csv` `(443, 55)` in original physical engineering units (unscaled, preserving interpretability for Random Forest, Gradient Boosting, and SHAP).
3. **Linear-Model Pipeline (`build_linear_preprocessing_pipeline`)**:
   - Appends `StandardScaler()` fitted strictly on the `55` selected training features, producing `X_train_linear.csv` `(1762, 55)` (`max |mean| = 0.0`) and `X_test_linear.csv` `(443, 55)` (`max |mean| = 1.207299`).
4. **Cross-Validation Compatibility**:
   - Because `PumpLeakageFeatureSelector` is a standard `BaseEstimator`/`TransformerMixin`, `build_tree_preprocessing_pipeline()` and `build_linear_preprocessing_pipeline()` can be passed directly into `StratifiedGroupKFold` cross-validation on Day 2 so every fold re-fits imputation, deduplication, and scaling strictly on its training fold.

---

## 6. Automated Test Verification

Verified via `backend/tests/test_preprocessing_pipeline.py`:
- Missing value (`NaN`) imputation strictly from train medians
- Infinite value (`+inf`, `-inf`) sanitization and imputation
- Constant & quasi-constant feature removal + safe zero-mean `PS4` handling (`drop_ps4=True` and `drop_ps4=False`)
- Hard rejection of forbidden identifier/target leakage in `X` and overlapping `block_id`s
- Train/test schema consistency, physical-scale preservation in tree pipeline, and train-only `StandardScaler` behavior in linear pipeline
