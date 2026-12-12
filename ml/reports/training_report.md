# AEGIS Model Training & Comparison Report (`v1.0.0`)

## 1. Training Configuration & Anti-Leakage Controls

- **Target Variable**: `internal_pump_leakage` (`0`: No leakage, `1`: Weak leakage, `2`: Severe leakage)
- **Training Data**: `ml/data/processed/train.csv` (`1,762` cycles across `167` contiguous `block_id` groups; class counts `{0: 978, 1: 392, 2: 392}`)
- **Held-Out Test Data**: `ml/data/processed/test.csv` (`443` cycles across `27` unseen `block_id` groups; class counts `{0: 243, 1: 100, 2: 100}`)
- **Validation Strategy**: `StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=42)` grouped by `block_id` strictly inside `train.csv`. Each fold fits `PumpLeakageFeatureSelector` (median imputation, constant/quasi-constant removal, `PS4` removal, `|r| >= 0.99` deduplication -> `55` features), optional `StandardScaler` (for Logistic Regression), and the classifier strictly on the training fold.
- **Class Imbalance Handling**: All three models use `class_weight="balanced"` to prevent majority class `0` (`55.5%`) from suppressing weak (`22.2%`) and severe (`22.2%`) leakage recall.
- **Model Selection Rule**: Strongest model is chosen **strictly on 5-Fold Group-CV validation metrics** (`macro_f1`, tie-broken by `severe_leakage_recall` and steady-state `macro_f1`). `test.csv` was evaluated once after training and never used for hyperparameter tuning or model selection.
- **No Synthetic Data**: Simulator readings were strictly excluded from training and evaluation.

---

## 2. Candidate Models (`ml/train.py`, `random_state=42`)

1. **Logistic Regression (`logistic_regression.joblib`)**: `StandardScaler` + `LogisticRegression(class_weight="balanced", max_iter=2000, random_state=42)`
2. **Random Forest (`random_forest.joblib`)**: Unscaled tree preprocessor + `RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced", random_state=42)`
3. **Histogram Gradient Boosting (`hist_gradient_boosting.joblib`)**: Unscaled tree preprocessor + `HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=20, class_weight="balanced", random_state=42)`

---

## 3. Group-Aware 5-Fold Cross-Validation Results (Train Split, `n = 1,762`)

### Overall Out-of-Fold CV Performance

| Model | Accuracy | Macro Precision | Macro Recall | Macro F1 | Fold Macro F1 (Mean ± Std) | Severe Leakage Recall (`Class 2`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Logistic Regression** | `0.9818` | `0.9747` | `0.9835` | `0.9789` | `0.9790 ± 0.0118` | `0.9898` |
| **Random Forest** | `0.9875` | `0.9815` | `0.9823` | `0.9818` | `0.9819 ± 0.0171` | `0.9847` |
| **HistGradientBoosting** | **`0.9926`** | **`0.9895`** | **`0.9895`** | **`0.9895`** | **`0.9895 ± 0.0115`** | **`0.9923`** |

### Per-Class CV Precision & Recall + Steady-State (`stable_flag == 0`, `n = 1,229`)

| Model | P (`0`) | P (`1`) | P (`2`) | R (`0`) | R (`1`) | R (`2` Severe) | Steady-State Accuracy | Steady-State Macro F1 | Steady-State Severe Recall |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Logistic Regression** | `0.9979` | `0.9390` | `0.9873` | `0.9785` | `0.9821` | `0.9898` | `0.9886` | `0.9882` | `0.9895` |
| **Random Forest** | `1.0000` | `0.9844` | `0.9602` | `0.9980` | `0.9643` | `0.9847` | `0.9821` | `0.9809` | `0.9842` |
| **HistGradientBoosting** | `0.9990` | `0.9922` | `0.9774` | `0.9990` | `0.9770` | **`0.9923`** | **`0.9902`** | **`0.9896`** | **`0.9947`** |

**CV Confusion Matrix — HistGradientBoosting (`n = 1,762` OOF):**
- True `0`: `[977, 0, 1]`
- True `1`: `[1, 383, 8]`
- True `2`: `[0, 3, 389]`

---

## 4. Held-Out Test Set Evaluation (`n = 443`, `27` Unseen Blocks)

*(Reported once for honest generalization auditing; not used for selection or tuning.)*

| Model | Test Accuracy | Test Macro Precision | Test Macro Recall | Test Macro F1 | Test Severe Leakage Recall (`Class 2`) | Steady-State Test Macro F1 (`n = 220`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Logistic Regression** | `0.9549` | `0.9444` | `0.9647` | `0.9528` | **`0.9800`** | **`0.9741`** |
| **Random Forest** | **`0.9819`** | **`0.9744`** | **`0.9733`** | **`0.9733`** | `0.9300` | `0.9733` |
| **HistGradientBoosting** | `0.9797` | `0.9730` | `0.9700` | `0.9708` | `0.9200` | `0.9634` |

### Per-Class Held-Out Test Breakdown

| Model | P (`0`) | P (`1`) | P (`2`) | R (`0`) | R (`1`) | R (`2` Severe) | Test Confusion Matrix (`[0, 1, 2]`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **Logistic Regression** | `0.9913` | `0.8522` | `0.9899` | `0.9342` | `0.9800` | `0.9800` | `[[227, 16, 0], [1, 98, 1], [1, 1, 98]]` |
| **Random Forest** | `1.0000` | `0.9340` | `0.9894` | `1.0000` | `0.9900` | `0.9300` | `[[243, 0, 0], [0, 99, 1], [0, 7, 93]]` |
| **HistGradientBoosting** | `0.9959` | `0.9340` | `0.9892` | `1.0000` | `0.9900` | `0.9200` | `[[243, 0, 0], [0, 99, 1], [1, 7, 92]]` |

---

## 5. Analysis & Model Recommendation

### Key Engineering Observations
1. **Strongest Validation Model (`HistGradientBoosting`)**: Across 5-fold group-aware CV (`167` blocks), `HistGradientBoostingClassifier` leads on **every primary validation metric**: overall Macro F1 (`0.9895` vs RF `0.9818`, LR `0.9789`), steady-state Macro F1 (`0.9896`), and severe leakage recall (`0.9923` overall, `0.9947` steady-state) with the lowest fold-to-fold variance (`±0.0115`).
2. **Held-Out Generalization Nuance**: On the single `27`-block held-out test split, both tree models achieved `98%+` accuracy (`RF: 0.9819`, `HGB: 0.9797`) with `0–1` false positives on healthy pumps, while misclassifying `7` severe-leakage cycles (`class 2`) as weak leakage (`class 1`) — still flagging them as degraded (`leakage > 0`) rather than healthy, except `1` cycle in HGB. Meanwhile, `LogisticRegression` caught `98/100` severe leakage cycles (`0.9800`) at the cost of `16` false-positive warnings on healthy (`0`) warm-up cycles (`precision_class_1 = 0.8522`).
3. **Maintenance & SHAP Compatibility**: `HistGradientBoostingClassifier` natively supports exact, fast `shap.TreeExplainer` attributions on unscaled physical features (`SE_rms`, `FS1_mean`, `EPS1_rms`, `PS3_rms`, `VS1_mean`), giving maintenance engineers clear physical diagnostics without scaling distortion.

### Recommendation
Select **`HistGradientBoostingClassifier` (`ml/models/v1.0.0/hist_gradient_boosting.joblib`)** as the primary AEGIS `v1.0.0` predictive model based on its superior 5-fold Group-CV performance (`0.9895` Macro F1, `0.9923` severe leakage recall, `0.9902` steady-state accuracy) and `TreeExplainer` SHAP compatibility. In operational alerting, pair class probabilities (`P(class 2)` + `P(class 1)`) with conservative escalation thresholds (e.g., triggering a high-priority warning whenever `P(leakage > 0) >= 0.50` or `P(class 2) >= 0.30`) so borderline severe-vs-weak cases are never under-escalated.

---

## 6. Saved Versioned Artifacts

- Registry: [model_registry.json](../models/model_registry.json) (`active_version: "v1.0.0"`)
- Version Metadata: [training_metadata.json](../models/v1.0.0/training_metadata.json)
- Comparison CSV: [model_comparison.csv](model_comparison.csv)
- Pipelines & Models (`ml/models/v1.0.0/`): `preprocessing_tree.joblib`, `preprocessing_linear.joblib`, `logistic_regression.joblib`, `random_forest.joblib`, `hist_gradient_boosting.joblib`
