"""Reproducible, leakage-free preprocessing and feature engineering pipeline
for AEGIS internal_pump_leakage classification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SENSORS: tuple[str, ...] = (
    "PS1",
    "PS2",
    "PS3",
    "PS4",
    "PS5",
    "PS6",
    "EPS1",
    "FS1",
    "FS2",
    "TS1",
    "TS2",
    "TS3",
    "TS4",
    "VS1",
    "CE",
    "CP",
    "SE",
)
STATS: tuple[str, ...] = ("mean", "std", "min", "max", "rms", "range", "cv")
ENGINEERED_FEATURES: tuple[str, ...] = tuple(
    f"{sensor}_{stat}" for sensor in SENSORS for stat in STATS
)

PUMP_CIRCUIT_SENSORS: frozenset[str] = frozenset(
    {"SE", "FS1", "EPS1", "PS1", "PS2", "PS3", "VS1"}
)

IDENTIFIER_COLUMNS: tuple[str, ...] = ("cycle_id", "block_id")
TARGET_COLUMNS: tuple[str, ...] = (
    "cooler_condition",
    "valve_condition",
    "internal_pump_leakage",
    "hydraulic_accumulator",
    "stable_flag",
)
FORBIDDEN_FEATURE_COLUMNS: frozenset[str] = frozenset(IDENTIFIER_COLUMNS + TARGET_COLUMNS)
PRIMARY_TARGET = "internal_pump_leakage"


def sanitize_infinite_values(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with +/-inf replaced by NaN so imputers handle them safely."""
    cleaned = df.copy()
    numeric_cols = cleaned.select_dtypes(include=[np.number]).columns
    cleaned[numeric_cols] = cleaned[numeric_cols].replace([np.inf, -np.inf], np.nan)
    return cleaned


def verify_engineered_features(df: pd.DataFrame, check_finite: bool = True) -> None:
    """Verify schema and mathematical consistency of the 119 engineered features."""
    missing_cols = [col for col in ENGINEERED_FEATURES if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing expected engineered feature columns: {missing_cols[:5]}")

    feature_block = df[list(ENGINEERED_FEATURES)]
    if check_finite:
        arr = feature_block.to_numpy(dtype=np.float64)
        if np.isnan(arr).any() or np.isinf(arr).any():
            raise ValueError("Engineered feature matrix contains unexpected NaN or Inf values.")

    for sensor in SENSORS:
        s_min = df[f"{sensor}_min"]
        s_mean = df[f"{sensor}_mean"]
        s_max = df[f"{sensor}_max"]
        s_rms = df[f"{sensor}_rms"]
        s_std = df[f"{sensor}_std"]
        s_range = df[f"{sensor}_range"]
        s_cv = df[f"{sensor}_cv"]

        valid = s_min.notna() & s_mean.notna() & s_max.notna() & s_rms.notna()
        if not (s_min[valid] <= s_mean[valid] + 1e-9).all():
            raise ValueError(f"Invariant failed for {sensor}: min > mean")
        if not (s_mean[valid] <= s_max[valid] + 1e-9).all():
            raise ValueError(f"Invariant failed for {sensor}: mean > max")
        if not np.allclose(s_range[valid], s_max[valid] - s_min[valid], atol=1e-9):
            raise ValueError(f"Invariant failed for {sensor}: range != max - min")
        if not (s_rms[valid] + 1e-9 >= s_mean[valid].abs()).all():
            raise ValueError(f"Invariant failed for {sensor}: rms < |mean|")
        if not (s_std[s_std.notna()] >= 0).all() or not (s_cv[s_cv.notna()] >= 0).all():
            raise ValueError(f"Invariant failed for {sensor}: negative std or cv")


def verify_leakage_free_split(train_df: pd.DataFrame, test_df: pd.DataFrame) -> dict[str, Any]:
    """Ensure train and test preserve block-level separation and identical feature schema."""
    for req_col in ("cycle_id", "block_id", PRIMARY_TARGET, "stable_flag"):
        if req_col not in train_df.columns or req_col not in test_df.columns:
            raise ValueError(f"Required metadata/target column '{req_col}' missing from split.")

    overlap_blocks = set(train_df["block_id"]).intersection(set(test_df["block_id"]))
    if overlap_blocks:
        raise ValueError(
            f"Block-level data leakage detected: {len(overlap_blocks)} overlapping block_ids."
        )

    overlap_cycles = set(train_df["cycle_id"]).intersection(set(test_df["cycle_id"]))
    if overlap_cycles:
        raise ValueError(
            f"Cycle-level data leakage detected: {len(overlap_cycles)} overlapping cycle_ids."
        )

    return {
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "train_blocks": int(train_df["block_id"].nunique()),
        "test_blocks": int(test_df["block_id"].nunique()),
        "overlapping_blocks": 0,
        "overlapping_cycles": 0,
    }


def extract_model_inputs(
    df: pd.DataFrame,
    target_column: str = PRIMARY_TARGET,
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    """Separate the 119 engineered features from targets and evaluation metadata."""
    missing = [col for col in ENGINEERED_FEATURES if col not in df.columns]
    if missing:
        raise ValueError(f"Input dataframe missing engineered features: {missing[:5]}")

    X = df[list(ENGINEERED_FEATURES)].copy()
    y = df[target_column].astype(int).copy() if target_column in df.columns else pd.Series(dtype=int)

    meta_cols = [c for c in ("cycle_id", "block_id", PRIMARY_TARGET, "stable_flag") if c in df.columns]
    metadata = df[meta_cols].copy()
    return X, y, metadata


class PumpLeakageFeatureSelector(BaseEstimator, TransformerMixin):
    """Fit-on-train-only imputer and explicit, auditable feature filter.

    Handles +/-inf conversion, median imputation, zero-mean PS4 removal,
    constant/quasi-constant filtering, and collinearity deduplication without
    ever touching test rows or target/identifier columns.
    """

    def __init__(
        self,
        drop_ps4: bool = True,
        quasi_constant_zero_threshold: float = 0.95,
        min_std_threshold: float = 1e-4,
        collinearity_threshold: float = 0.99,
        pump_circuit_only: bool = False,
    ) -> None:
        self.drop_ps4 = drop_ps4
        self.quasi_constant_zero_threshold = quasi_constant_zero_threshold
        self.min_std_threshold = min_std_threshold
        self.collinearity_threshold = collinearity_threshold
        self.pump_circuit_only = pump_circuit_only

    def _validate_no_forbidden_columns(self, X: pd.DataFrame) -> None:
        leaked = sorted(FORBIDDEN_FEATURE_COLUMNS.intersection(X.columns))
        if leaked:
            raise ValueError(
                f"Forbidden identifier/target columns found in model features X: {leaked}"
            )

    def fit(self, X: pd.DataFrame, y: Optional[pd.Series] = None) -> "PumpLeakageFeatureSelector":
        if not isinstance(X, pd.DataFrame):
            raise TypeError("PumpLeakageFeatureSelector expects a pandas DataFrame input.")

        self._validate_no_forbidden_columns(X)
        self.input_features_ = list(X.columns)

        cleaned = sanitize_infinite_values(X)
        self.imputer_ = SimpleImputer(strategy="median")
        imputed_arr = self.imputer_.fit_transform(cleaned)
        imputed_df = pd.DataFrame(imputed_arr, columns=self.input_features_, index=X.index)

        self.removal_log_: dict[str, dict[str, Any]] = {}
        candidates: list[str] = []

        for col in self.input_features_:
            sensor = col.split("_", 1)[0]
            if self.pump_circuit_only and sensor not in PUMP_CIRCUIT_SENSORS:
                self.removal_log_[col] = {
                    "reason": "DROP_NON_PUMP_CIRCUIT",
                    "detail": f"Excluded by pump_circuit_only=True (sensor={sensor}).",
                }
                continue

            if self.drop_ps4 and sensor == "PS4":
                zero_frac = float((imputed_df[col] == 0).mean())
                self.removal_log_[col] = {
                    "reason": "DROP_PS4_ZERO_INFLATED",
                    "detail": (
                        f"PS4 excluded due to zero-mean cooler-state confounding "
                        f"(train_zero_fraction={zero_frac:.4f})."
                    ),
                }
                continue

            col_series = imputed_df[col]
            col_std = float(col_series.std(ddof=0))
            zero_frac = float((col_series == 0).mean())

            if col_std == 0.0:
                self.removal_log_[col] = {
                    "reason": "DROP_CONSTANT",
                    "detail": "Zero standard deviation in training split.",
                }
                continue

            if zero_frac > self.quasi_constant_zero_threshold or col_std < self.min_std_threshold:
                self.removal_log_[col] = {
                    "reason": "DROP_QUASI_CONSTANT",
                    "detail": f"train_std={col_std:.6g}, zero_fraction={zero_frac:.4f}.",
                }
                continue

            candidates.append(col)

        # Rank candidates strictly on training split so deduplication keeps stronger signal first.
        if y is not None and len(y) == len(imputed_df):
            y_series = pd.Series(np.asarray(y), index=imputed_df.index)
            scores = {
                col: abs(float(imputed_df[col].corr(y_series, method="spearman")))
                for col in candidates
            }
            ordered = sorted(
                candidates,
                key=lambda c: (0.0 if np.isnan(scores[c]) else scores[c], float(imputed_df[c].std(ddof=0))),
                reverse=True,
            )
        else:
            ordered = sorted(
                candidates,
                key=lambda c: float(imputed_df[c].std(ddof=0)),
                reverse=True,
            )

        corr_matrix = imputed_df[candidates].corr().abs() if candidates else pd.DataFrame()
        kept: list[str] = []

        for col in ordered:
            matched_rep = None
            matched_corr = 0.0
            for rep in kept:
                pair_corr = float(corr_matrix.loc[col, rep])
                if not np.isnan(pair_corr) and pair_corr >= self.collinearity_threshold:
                    matched_rep = rep
                    matched_corr = pair_corr
                    break
            if matched_rep is not None:
                self.removal_log_[col] = {
                    "reason": "DROP_REDUNDANT",
                    "detail": (
                        f"Collinear with '{matched_rep}' on training split "
                        f"(|r|={matched_corr:.5f} >= {self.collinearity_threshold})."
                    ),
                    "representative": matched_rep,
                }
            else:
                kept.append(col)

        # Preserve deterministic original column order among kept features
        kept_set = set(kept)
        self.selected_features_ = [c for c in self.input_features_ if c in kept_set]
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        if not hasattr(self, "selected_features_"):
            raise RuntimeError("PumpLeakageFeatureSelector must be fitted before transform().")
        if not isinstance(X, pd.DataFrame):
            raise TypeError("PumpLeakageFeatureSelector expects a pandas DataFrame input.")

        self._validate_no_forbidden_columns(X)
        missing = [c for c in self.input_features_ if c not in X.columns]
        if missing:
            raise ValueError(f"Transform input missing expected features: {missing[:5]}")

        cleaned = sanitize_infinite_values(X[self.input_features_])
        imputed_arr = self.imputer_.transform(cleaned)
        imputed_df = pd.DataFrame(imputed_arr, columns=self.input_features_, index=X.index)
        return imputed_df[self.selected_features_].copy()

    def get_feature_names_out(self, input_features=None) -> np.ndarray:
        return np.asarray(self.selected_features_, dtype=object)


def build_tree_preprocessing_pipeline(
    drop_ps4: bool = True,
    pump_circuit_only: bool = False,
) -> Pipeline:
    """Preprocessing pipeline for tree-based models (imputed, deduplicated, unscaled)."""
    selector = PumpLeakageFeatureSelector(
        drop_ps4=drop_ps4,
        pump_circuit_only=pump_circuit_only,
    )
    return Pipeline([("selector", selector)])


def build_linear_preprocessing_pipeline(
    drop_ps4: bool = True,
    pump_circuit_only: bool = False,
) -> Pipeline:
    """Preprocessing pipeline for linear/distance models (selector + StandardScaler)."""
    selector = PumpLeakageFeatureSelector(
        drop_ps4=drop_ps4,
        pump_circuit_only=pump_circuit_only,
    )
    pipe = Pipeline([("selector", selector), ("scaler", StandardScaler())])
    pipe.set_output(transform="pandas")
    return pipe


def prepare_modeling_datasets(
    processed_dir: Path,
    drop_ps4: bool = True,
) -> dict[str, Any]:
    """Load split CSVs, verify integrity, fit train-only pipelines, and persist artifacts."""
    train_df = pd.read_csv(processed_dir / "train.csv")
    test_df = pd.read_csv(processed_dir / "test.csv")

    split_audit = verify_leakage_free_split(train_df, test_df)
    verify_engineered_features(train_df, check_finite=True)
    verify_engineered_features(test_df, check_finite=True)

    X_train_raw, y_train, meta_train = extract_model_inputs(train_df)
    X_test_raw, y_test, meta_test = extract_model_inputs(test_df)

    tree_pipe = build_tree_preprocessing_pipeline(drop_ps4=drop_ps4)
    linear_pipe = build_linear_preprocessing_pipeline(drop_ps4=drop_ps4)

    # Fit strictly on training data only
    X_train_tree = tree_pipe.fit_transform(X_train_raw, y_train)
    X_test_tree = tree_pipe.transform(X_test_raw)

    X_train_linear = linear_pipe.fit_transform(X_train_raw, y_train)
    X_test_linear = linear_pipe.transform(X_test_raw)

    selector: PumpLeakageFeatureSelector = tree_pipe.named_steps["selector"]

    X_train_tree.to_csv(processed_dir / "X_train_tree.csv", index=False)
    X_test_tree.to_csv(processed_dir / "X_test_tree.csv", index=False)
    X_train_linear.to_csv(processed_dir / "X_train_linear.csv", index=False)
    X_test_linear.to_csv(processed_dir / "X_test_linear.csv", index=False)
    meta_train.to_csv(processed_dir / "y_train_meta.csv", index=False)
    meta_test.to_csv(processed_dir / "y_test_meta.csv", index=False)

    joblib.dump(tree_pipe, processed_dir / "modeling_tree_pipeline.joblib")
    joblib.dump(linear_pipe, processed_dir / "modeling_linear_pipeline.joblib")

    removal_counts: dict[str, int] = {}
    for info in selector.removal_log_.values():
        reason = info["reason"]
        removal_counts[reason] = removal_counts.get(reason, 0) + 1

    audit = {
        "split_audit": split_audit,
        "input_feature_count": len(selector.input_features_),
        "selected_feature_count": len(selector.selected_features_),
        "selected_features": selector.selected_features_,
        "removal_counts": removal_counts,
        "removal_log": selector.removal_log_,
        "linear_train_max_abs_mean": round(float(X_train_linear.mean().abs().max()), 12),
        "linear_test_max_abs_mean": round(float(X_test_linear.mean().abs().max()), 6),
        "tree_train_shape": list(X_train_tree.shape),
        "tree_test_shape": list(X_test_tree.shape),
        "linear_train_shape": list(X_train_linear.shape),
        "linear_test_shape": list(X_test_linear.shape),
    }

    with (processed_dir / "pipeline_audit.json").open("w", encoding="utf-8") as handle:
        json.dump(audit, handle, indent=2)

    return audit


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build and run leakage-free modeling preprocessing pipelines."
    )
    parser.add_argument(
        "--processed-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "data" / "processed",
        help="Directory containing train.csv and test.csv.",
    )
    parser.add_argument(
        "--keep-ps4",
        action="store_true",
        help="Retain PS4_* features instead of dropping zero-inflated PS4 channels.",
    )
    args = parser.parse_args()

    audit = prepare_modeling_datasets(
        processed_dir=args.processed_dir,
        drop_ps4=not args.keep_ps4,
    )
    print(
        json.dumps(
            {
                "split_audit": audit["split_audit"],
                "input_feature_count": audit["input_feature_count"],
                "selected_feature_count": audit["selected_feature_count"],
                "removal_counts": audit["removal_counts"],
                "linear_train_max_abs_mean": audit["linear_train_max_abs_mean"],
                "linear_test_max_abs_mean": audit["linear_test_max_abs_mean"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
