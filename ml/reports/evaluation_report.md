# AEGIS Independent ML Model Audit & Evaluation Report

**Audited Model:** `hist_gradient_boosting` (`v1.0.0`, selected on 5-Fold Group-CV)  
**Comparison Baselines Audited:** `random_forest` (`v1.0.0`), `logistic_regression` (`v1.0.0`)  
**Evaluation Dataset:** Untouched held-out `ml/data/processed/test.csv` (`n = 443` cycles across `27` unseen operating-condition blocks)

---

## 1. Selected Model Performance Across Required Test Slices

| Test Slice | Samples (`n`) | True Class Support (`0 / 1 / 2`) | Accuracy | Macro Precision (3-Class) | Macro Recall (3-Class) | Macro F1 (3-Class) | Macro F1 (Present Classes) | Severe Leakage Recall (`Class 2`) |
| :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **1. Overall Test** | `443` | `243 / 100 / 100` | `0.9797` | `0.9730` | `0.9700` | `0.9708` | `0.9708` | **`0.9200`** (`92/100`) |
| **2. Steady-State (`stable_flag == 0`)** | `220` | `20 / 100 / 100` | `0.9591` | `0.9585` | `0.9700` | `0.9634` | `0.9634` | **`0.9200`** (`92/100`) |
| **3. Warm-Up (`stable_flag == 1`)** | `223` | `223 / 0 / 0` | **`1.0000`** | `0.3333`\* | `0.3333`\* | `0.3333`\* | **`1.0000`** | `N/A` (`0` severe samples) |

\* *Note: In the `stable_flag == 1` test slice, only class `0` (`223` cycles) is present (`0` samples in classes `1` and `2`). Standard 3-class macro averaging assigns `0.0` to absent classes `1` and `2` (`1.0/3 = 0.3333`), whereas `macro_f1_present_classes` is `1.0000` (`223/223` correctly classified as healthy).*

### Per-Class Precision, Recall & F1 (`hist_gradient_boosting`, Overall Test `n = 443`)

| Class | Precision | Recall | F1-Score | Support |
| :--- | ---: | ---: | ---: | ---: |
| `0` (No Leakage) | `0.9959` | `1.0000` | `0.9979` | `243` |
| `1` (Weak Leakage) | `0.9340` | `0.9900` | `0.9612` | `100` |
| `2` (Severe Leakage) | `0.9892` | `0.9200` | `0.9534` | `100` |

**Overall Test Confusion Matrix (`[0, 1, 2]`):**
- True `0`: `[243, 0, 0]`
- True `1`: `[0, 99, 1]`
- True `2`: `[1, 7, 92]`

![Confusion Matrices Across Slices](confusion_matrix.png)

---

## 2. Cross-Model Comparison on Held-Out Slices

| Model | Overall Acc / Macro F1 | Steady-State (`stable=0`) Acc / Macro F1 | Warm-Up (`stable=1`) Acc | Severe Recall (`Class 2`) | Total Errors |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **`logistic_regression`** | `0.9549` / `0.9528` | **`0.9818`** / **`0.9741`** | `0.9283` (`16` FP in `block 0`) | **`0.9800`** | `20` |
| **`random_forest`** | **`0.9819`** / **`0.9733`** | `0.9636` / `0.9733` | **`1.0000`** | `0.9300` | `8` |
| **`hist_gradient_boosting`** | `0.9797` / `0.9708` | `0.9591` / `0.9634` | **`1.0000`** | `0.9200` | `9` |

---

## 3. Detailed Audit Investigations

### A. False Negatives for Severe Leakage (`hist_gradient_boosting`: `8 / 100`)
- **`7` out of `8`** severe leakage false negatives were predicted as **Weak Leakage (`1`)**, meaning the asset was still flagged as degraded rather than healthy.
- **`1` critical false negative (`cycle_id = 212`, `block_id = 2`)** was misclassified as **No Leakage (`0`)** with high confidence (`prob_0 = 0.9999`), where `SE_rms = 61.37%` and `FS1_mean = 6.47 l/min` closely resembled a healthy cycle despite `cooler_condition = 3` and `valve_condition = 73`.
- **Concentration by Operating Block**: **`5` of `8`** severe false negatives (`cycles 975, 977, 978, 979, 982`) occurred in a single unseen operating block (**`block_id = 70`**, `cooler=20`, `valve=100`, `accumulator=130`), **`2`** in **`block_id = 2`** (`cycles 212, 213`), and **`1`** in **`block_id = 37`** (`cycle 514`, borderline `prob_1 = 0.6538`, `prob_2 = 0.3461`).

### B. Confusion Between Weak (`1`) and Severe (`2`) Leakage (`8` errors)
- `7` cycles: True `2` -> Predicted `1` (`block_id = 70`: 5 cycles; `block_id = 2`: 1 cycle; `block_id = 37`: 1 cycle).
- `1` cycle: True `1` -> Predicted `2` (`cycle_id = 398`, `block_id = 24`, `SE_rms = 42.88%`, `FS1_mean = 3.32 l/min`).
- **Root Cause**: In `block_id = 70` (`cycles 973–982`), `SE_rms` (`61.03–61.34%`) and `FS1_mean` (`6.35–6.37 l/min`) overlap weak-leakage levels under superimposed `cooler=20` / `accumulator=130` conditions. Both tree models (`RandomForest` and `HistGradientBoosting`) made nearly identical errors in `block_id = 70` (`5` errors each) and `block_id = 2` (`2` errors each), indicating an overlapping operating-regime boundary for axis-aligned splits on cycle-level summary statistics rather than a coding bug. Conversely, `LogisticRegression` missed `0` cycles in `block_id = 70` (`0.9800` severe recall overall).

### C. Warm-Up-Related Misclassification (`stable_flag == 1`, `n = 223`)
- **`HistGradientBoosting` & `RandomForest`**: **`0` warm-up misclassifications** (`223/223` = `100%`).
- **`LogisticRegression`**: **`16` warm-up misclassifications** (all in `block_id = 0`, predicting healthy warm-up cycles as weak leakage `1`, lowering warm-up accuracy to `0.9283`).
- **Limitation**: Because `test.csv` contains `0` warm-up cycles with `internal_pump_leakage in {1, 2}` (and `train.csv` has only `24` across `1,762` rows), warm-up recall on faulty pumps cannot be meaningfully validated from this dataset.

### D. Potential Data Leakage Audit
- **Split Separation**: `0` overlapping `block_id`s (`167` train blocks vs `27` test blocks) and `0` overlapping `cycle_id`s.
- **Target & Flag Exclusion**: Verified `train_meta["selected_features"]` (`55` features) contains **0** forbidden columns (`cycle_id`, `block_id`, `stable_flag`, `cooler_condition`, `valve_condition`, `internal_pump_leakage`, `hydraulic_accumulator`).
- **Preprocessor Fit Isolation**: `SimpleImputer`, feature selection, and `StandardScaler` were fit strictly on `train.csv` inside each CV fold and final fit.

### E. Model Overfitting Analysis (Train vs. 5-Fold Group-CV vs. Held-Out Test)

| Model | Train Resubstitution F1 | 5-Fold Group-CV F1 | Held-Out Test F1 | Train − CV Gap | CV − Test Gap |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **`logistic_regression`** | `0.9963` | `0.9789` | `0.9528` | `+0.0174` | `+0.0261` |
| **`random_forest`** | `0.9994` | `0.9818` | `0.9733` | `+0.0176` | `+0.0085` |
| **`hist_gradient_boosting`** | `1.0000` | `0.9895` | `0.9708` | `+0.0105` | `+0.0187` |

- `HistGradientBoosting` achieves `1.0000` on training resubstitution, `0.9895` on 5-fold Group-CV (`-0.0105` gap), and `0.9708` on the `27`-block held-out test set (`-0.0187` CV-to-test gap).
- The `~1.9%` CV-to-test drop is driven primarily by a single unseen operating regime (`block_id = 70` contributing `5` of `9` errors) and limited `27`-block test diversity rather than severe memorization, though perfect `1.0000` training resubstitution confirms tree leaves fit the `167` training blocks tightly.

---

## 4. Limitations & Suitability Assessment

### Limitations
1. **Single Experimental Rig**: All `2,205` cycles come from one laboratory hydraulic test rig under fixed 60 s load cycles.
2. **Small Number of Independent Blocks**: Only `27` contiguous operating blocks exist in `test.csv`; `5` errors in one block (`block_id = 70`) swing severe recall by `5%`.
3. **Summary-Feature Blind Spot Under Superimposed Faults**: Cycle-level statistics lose sub-cycle dynamic phase shapes needed to separate superimposed faults in regimes like `block_id = 70` (`cycle_id = 212` false negative to `0` at `prob_0 = 0.9999`).
4. **Warm-Up Fault Coverage**: Virtually all warm-up (`stable_flag == 1`) samples in the UCI dataset are healthy (`223/223` in test), so warm-up fault sensitivity is untested.

### Suitability Verdict
- **Suitable for AEGIS Demonstration & Internship Prototype? YES.** `97.97%` overall test accuracy (`95.91%` on steady-state cycles) with `99%` weak-leakage recall, `92%` severe-leakage recall (`99/100` weak + `92/100` severe detected as degraded), and zero false alarms on healthy pumps demonstrates strong real-world diagnostic capability.
- **Ready for Unattended Production Deployment Without Further Validation? NO.** Before field deployment, the model requires multi-asset/multi-load calibration data, sub-cycle/frequency-domain features for superimposed fault disambiguation (specifically `block_id = 70`-like regimes), and probability-calibrated alert thresholds (for example, escalating `P(class 2) >= 0.30` or combining HGB with linear/probabilistic safeguards so borderline severe leaks like `cycle_id = 514` are never under-classified).
