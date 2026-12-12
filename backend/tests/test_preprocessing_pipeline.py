from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.preprocessing_pipeline import (
    ENGINEERED_FEATURES,
    PRIMARY_TARGET,
    PumpLeakageFeatureSelector,
    build_linear_preprocessing_pipeline,
    build_tree_preprocessing_pipeline,
    extract_model_inputs,
    verify_engineered_features,
    verify_leakage_free_split,
)

PROCESSED_DIR = Path(__file__).resolve().parents[2] / "ml" / "data" / "processed"


def _make_synthetic_dataset(n_rows: int = 30, seed: int = 123) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    data: dict[str, np.ndarray] = {
        "cycle_id": np.arange(n_rows),
        "block_id": np.repeat(np.arange(6), n_rows // 6),
    }
    sensors = (
        "PS1", "PS2", "PS3", "PS4", "PS5", "PS6", "EPS1",
        "FS1", "FS2", "TS1", "TS2", "TS3", "TS4", "VS1", "CE", "CP", "SE",
    )
    for s in sensors:
        if s == "PS4":
            # Half zero-mean cycles, half active cycles
            base = np.where(np.arange(n_rows) % 2 == 0, 0.0, rng.uniform(2.0, 9.0, n_rows))
            std = np.where(base == 0.0, 0.0, 0.5)
            s_min = np.where(base == 0.0, 0.0, base - 0.8)
            s_max = np.where(base == 0.0, 0.0, base + 0.8)
            rms = np.sqrt(base**2 + std**2)
            cv = np.divide(std, base, out=np.zeros_like(std), where=base != 0.0)
        else:
            base = rng.uniform(20.0, 60.0, n_rows)
            std = rng.uniform(0.5, 3.0, n_rows)
            s_min = np.zeros(n_rows) if s in {"PS2", "PS3", "SE"} else base - 2.0
            s_max = base + 2.0
            rms = np.sqrt(base**2 + std**2)
            cv = std / base

        data[f"{s}_mean"] = base
        data[f"{s}_std"] = std
        data[f"{s}_min"] = s_min
        data[f"{s}_max"] = s_max
        data[f"{s}_rms"] = rms
        data[f"{s}_range"] = s_max - s_min
        data[f"{s}_cv"] = cv

    data["cooler_condition"] = rng.choice([3, 20, 100], size=n_rows)
    data["valve_condition"] = rng.choice([73, 80, 90, 100], size=n_rows)
    data["internal_pump_leakage"] = np.tile([0, 1, 2], n_rows // 3)
    data["hydraulic_accumulator"] = rng.choice([90, 100, 115, 130], size=n_rows)
    data["stable_flag"] = rng.choice([0, 1], size=n_rows)
    return pd.DataFrame(data)


def test_missing_values_are_imputed_from_train_medians_only():
    df = _make_synthetic_dataset(30)
    train_df = df.iloc[:20].copy()
    test_df = df.iloc[20:].copy()

    X_train, y_train, _ = extract_model_inputs(train_df)
    X_test, _, _ = extract_model_inputs(test_df)

    expected_train_median = float(X_train["EPS1_rms"].median())
    X_train.iloc[0, X_train.columns.get_loc("EPS1_rms")] = np.nan
    X_test.iloc[0, X_test.columns.get_loc("EPS1_rms")] = np.nan
    # Skew remaining test values sharply so test median != train median
    X_test.iloc[1:, X_test.columns.get_loc("EPS1_rms")] = 9999.0

    # Compute expected train median after NaN injection
    fit_median = float(X_train["EPS1_rms"].median())
    assert fit_median != float(X_test["EPS1_rms"].median())
    assert expected_train_median >= 0.0

    pipe = build_tree_preprocessing_pipeline(drop_ps4=True)
    Xt_train = pipe.fit_transform(X_train, y_train)
    Xt_test = pipe.transform(X_test)

    assert not Xt_train.isna().any().any()
    assert not Xt_test.isna().any().any()
    assert Xt_test.iloc[0]["EPS1_rms"] == pytest.approx(fit_median)


def test_infinite_values_are_sanitized_and_imputed():
    df = _make_synthetic_dataset(30)
    X_train, y_train, _ = extract_model_inputs(df.iloc[:20])
    X_test, _, _ = extract_model_inputs(df.iloc[20:])

    X_train.iloc[2, X_train.columns.get_loc("FS1_mean")] = np.inf
    X_test.iloc[1, X_test.columns.get_loc("FS1_mean")] = -np.inf

    linear_pipe = build_linear_preprocessing_pipeline(drop_ps4=True)
    Xt_train = linear_pipe.fit_transform(X_train, y_train)
    Xt_test = linear_pipe.transform(X_test)

    assert np.isfinite(Xt_train.to_numpy()).all()
    assert np.isfinite(Xt_test.to_numpy()).all()


def test_constant_features_and_zero_mean_ps4_handling():
    df = _make_synthetic_dataset(30)
    verify_engineered_features(df, check_finite=True)

    X_train, y_train, _ = extract_model_inputs(df.iloc[:20])
    X_test, _, _ = extract_model_inputs(df.iloc[20:])

    # Default drop_ps4=True removes constant *_min and all PS4_* columns
    sel_drop = PumpLeakageFeatureSelector(drop_ps4=True).fit(X_train, y_train)
    for const_col in ("PS2_min", "PS3_min", "SE_min"):
        assert const_col not in sel_drop.selected_features_
        assert sel_drop.removal_log_[const_col]["reason"] == "DROP_CONSTANT"
    for stat in ("mean", "std", "min", "max", "rms", "range", "cv"):
        assert f"PS4_{stat}" not in sel_drop.selected_features_
        assert sel_drop.removal_log_[f"PS4_{stat}"]["reason"] == "DROP_PS4_ZERO_INFLATED"

    # When drop_ps4=False, zero-mean PS4 cycles remain finite and usable
    sel_keep = PumpLeakageFeatureSelector(drop_ps4=False).fit(X_train, y_train)
    Xt_test = sel_keep.transform(X_test)
    assert np.isfinite(Xt_test.to_numpy()).all()
    assert any(col.startswith("PS4_") for col in sel_keep.selected_features_)


def test_feature_target_and_identifier_leakage_is_blocked():
    df = _make_synthetic_dataset(30)
    X_train, y_train, meta_train = extract_model_inputs(df.iloc[:20])

    # Metadata preserves stable_flag for subset evaluation while X excludes it
    assert "stable_flag" in meta_train.columns
    assert "stable_flag" not in X_train.columns
    assert "cycle_id" not in X_train.columns
    assert "block_id" not in X_train.columns
    assert PRIMARY_TARGET not in X_train.columns

    for forbidden in ("internal_pump_leakage", "stable_flag", "cooler_condition", "cycle_id", "block_id"):
        bad_X = X_train.copy()
        bad_X[forbidden] = 1
        with pytest.raises(ValueError, match="Forbidden identifier/target"):
            PumpLeakageFeatureSelector().fit(bad_X, y_train)

    # Overlapping block_ids in split must raise ValueError
    overlap_test = df.iloc[20:].copy()
    overlap_test.iloc[0, overlap_test.columns.get_loc("block_id")] = df.iloc[0]["block_id"]
    with pytest.raises(ValueError, match="Block-level data leakage"):
        verify_leakage_free_split(df.iloc[:20], overlap_test)


def test_train_test_consistency_and_no_test_influence_on_real_processed_data():
    if not (PROCESSED_DIR / "train.csv").exists():
        pytest.skip("Processed UCI split not generated.")

    train_df = pd.read_csv(PROCESSED_DIR / "train.csv")
    test_df = pd.read_csv(PROCESSED_DIR / "test.csv")

    split_audit = verify_leakage_free_split(train_df, test_df)
    assert split_audit["overlapping_blocks"] == 0
    assert split_audit["overlapping_cycles"] == 0

    X_train, y_train, _ = extract_model_inputs(train_df)
    X_test, _, _ = extract_model_inputs(test_df)
    assert len(X_train.columns) == len(ENGINEERED_FEATURES) == 119

    tree_pipe = build_tree_preprocessing_pipeline(drop_ps4=True)
    linear_pipe = build_linear_preprocessing_pipeline(drop_ps4=True)

    Xt_train_tree = tree_pipe.fit_transform(X_train, y_train)
    Xt_test_tree = tree_pipe.transform(X_test)
    assert list(Xt_train_tree.columns) == list(Xt_test_tree.columns)
    assert len(Xt_train_tree.columns) == 55

    # Tree pipeline must preserve original physical scale (e.g. EPS1_rms ~ 2500 W)
    assert float(Xt_train_tree["EPS1_rms"].mean()) > 2000.0

    # Linear pipeline must standardize strictly on train
    Xt_train_lin = linear_pipe.fit_transform(X_train, y_train)
    Xt_test_lin = linear_pipe.transform(X_test)
    assert list(Xt_train_lin.columns) == list(Xt_test_lin.columns) == list(Xt_train_tree.columns)
    assert float(Xt_train_lin.mean().abs().max()) < 1e-12
    assert float(Xt_test_lin.mean().abs().max()) > 0.1
