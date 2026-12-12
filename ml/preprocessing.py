"""Reproducible data download, validation, feature extraction, and leakage-free splitting
for the UCI Condition Monitoring of Hydraulic Systems dataset (Dataset ID 447).
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import requests
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import StandardScaler

UCI_DATASET_URL = (
    "https://archive.ics.uci.edu/static/public/447/"
    "condition+monitoring+of+hydraulic+systems.zip"
)

SENSOR_SPECS: dict[str, dict[str, Any]] = {
    "PS1": {"quantity": "Pressure", "unit": "bar", "rate_hz": 100, "samples": 6000},
    "PS2": {"quantity": "Pressure", "unit": "bar", "rate_hz": 100, "samples": 6000},
    "PS3": {"quantity": "Pressure", "unit": "bar", "rate_hz": 100, "samples": 6000},
    "PS4": {"quantity": "Pressure", "unit": "bar", "rate_hz": 100, "samples": 6000},
    "PS5": {"quantity": "Pressure", "unit": "bar", "rate_hz": 100, "samples": 6000},
    "PS6": {"quantity": "Pressure", "unit": "bar", "rate_hz": 100, "samples": 6000},
    "EPS1": {"quantity": "Motor power", "unit": "W", "rate_hz": 100, "samples": 6000},
    "FS1": {"quantity": "Volume flow", "unit": "l/min", "rate_hz": 10, "samples": 600},
    "FS2": {"quantity": "Volume flow", "unit": "l/min", "rate_hz": 10, "samples": 600},
    "TS1": {"quantity": "Temperature", "unit": "C", "rate_hz": 1, "samples": 60},
    "TS2": {"quantity": "Temperature", "unit": "C", "rate_hz": 1, "samples": 60},
    "TS3": {"quantity": "Temperature", "unit": "C", "rate_hz": 1, "samples": 60},
    "TS4": {"quantity": "Temperature", "unit": "C", "rate_hz": 1, "samples": 60},
    "VS1": {"quantity": "Vibration", "unit": "mm/s", "rate_hz": 1, "samples": 60},
    "CE": {"quantity": "Cooling efficiency (virtual)", "unit": "%", "rate_hz": 1, "samples": 60},
    "CP": {"quantity": "Cooling power (virtual)", "unit": "kW", "rate_hz": 1, "samples": 60},
    "SE": {"quantity": "Efficiency factor", "unit": "%", "rate_hz": 1, "samples": 60},
}

TARGET_COLUMNS = [
    "cooler_condition",
    "valve_condition",
    "internal_pump_leakage",
    "hydraulic_accumulator",
    "stable_flag",
]

CONDITION_GROUP_COLUMNS = [
    "cooler_condition",
    "valve_condition",
    "internal_pump_leakage",
    "hydraulic_accumulator",
]


def download_and_extract_dataset(data_dir: Path, force: bool = False) -> Path:
    """Download the official UCI zip archive and extract raw files untouched."""
    raw_dir = data_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    zip_path = data_dir / "condition_monitoring_of_hydraulic_systems.zip"

    expected_files = [f"{sensor}.txt" for sensor in SENSOR_SPECS] + ["profile.txt"]
    if not force and all((raw_dir / name).exists() for name in expected_files):
        return raw_dir

    response = requests.get(UCI_DATASET_URL, stream=True, timeout=120)
    response.raise_for_status()
    with zip_path.open("wb") as handle:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                handle.write(chunk)

    with zipfile.ZipFile(zip_path, "r") as archive:
        archive.extractall(raw_dir)

    return raw_dir


def load_profile(raw_dir: Path) -> pd.DataFrame:
    """Load and validate cycle-level target annotations from profile.txt."""
    profile_path = raw_dir / "profile.txt"
    if not profile_path.exists():
        raise FileNotFoundError(f"Missing target file: {profile_path}")

    profile = pd.read_csv(profile_path, sep="\t", header=None, names=TARGET_COLUMNS)
    if profile.isna().any().any():
        raise ValueError("profile.txt contains unexpected missing values.")

    return profile


def extract_sensor_cycle_features(
    sensor_name: str, values: np.ndarray
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compute statistical features per 60-second working cycle for a single sensor.

    Uses zero-guarded coefficient of variation (std / mean) because sensors such as
    PS4 can be identically zero across all samples of a cycle.
    """
    mean = values.mean(axis=1)
    std = values.std(axis=1, ddof=0)
    minimum = values.min(axis=1)
    maximum = values.max(axis=1)
    rms = np.sqrt(np.mean(np.square(values), axis=1))
    signal_range = maximum - minimum

    cv = np.zeros_like(mean, dtype=np.float64)
    nonzero_mask = np.abs(mean) > 1e-9
    cv[nonzero_mask] = std[nonzero_mask] / np.abs(mean[nonzero_mask])

    features = pd.DataFrame(
        {
            f"{sensor_name}_mean": mean,
            f"{sensor_name}_std": std,
            f"{sensor_name}_min": minimum,
            f"{sensor_name}_max": maximum,
            f"{sensor_name}_rms": rms,
            f"{sensor_name}_range": signal_range,
            f"{sensor_name}_cv": cv,
        }
    )

    stats = {
        "shape": list(values.shape),
        "nan_count": int(np.isnan(values).sum()),
        "inf_count": int(np.isinf(values).sum()),
        "negative_count": int((values < 0).sum()),
        "zero_count": int((values == 0).sum()),
        "constant_cycles": int((std == 0).sum()),
        "zero_mean_cycles": int((~nonzero_mask).sum()),
        "global_mean": round(float(np.mean(values)), 6),
        "global_std": round(float(np.std(values)), 6),
        "global_min": round(float(np.min(values)), 6),
        "global_max": round(float(np.max(values)), 6),
        "global_rms": round(float(np.sqrt(np.mean(np.square(values)))), 6),
    }
    return features, stats


def assign_condition_blocks(profile: pd.DataFrame) -> pd.Series:
    """Assign contiguous operating-condition block IDs to prevent temporal leakage."""
    changed = (profile[CONDITION_GROUP_COLUMNS] != profile[CONDITION_GROUP_COLUMNS].shift()).any(
        axis=1
    )
    return changed.cumsum() - 1


def build_feature_dataset(raw_dir: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load raw sensor matrices, validate structure, and build cycle-level feature table."""
    profile = load_profile(raw_dir)
    n_cycles = len(profile)

    feature_frames: list[pd.DataFrame] = []
    sensor_audit: dict[str, Any] = {}

    for sensor_name, spec in SENSOR_SPECS.items():
        sensor_path = raw_dir / f"{sensor_name}.txt"
        if not sensor_path.exists():
            raise FileNotFoundError(f"Missing sensor file: {sensor_path}")

        arr = pd.read_csv(sensor_path, sep="\t", header=None).to_numpy(dtype=np.float64)
        if arr.shape != (n_cycles, spec["samples"]):
            raise ValueError(
                f"{sensor_name}.txt expected shape ({n_cycles}, {spec['samples']}), "
                f"got {arr.shape}"
            )
        if np.isnan(arr).any() or np.isinf(arr).any():
            raise ValueError(f"{sensor_name}.txt contains NaN or Inf values.")

        sensor_df, stats = extract_sensor_cycle_features(sensor_name, arr)
        feature_frames.append(sensor_df)
        sensor_audit[sensor_name] = {**spec, **stats}

    features_df = pd.concat(feature_frames, axis=1)
    dataset = pd.DataFrame(
        {
            "cycle_id": np.arange(n_cycles, dtype=np.int64),
            "block_id": assign_condition_blocks(profile).to_numpy(dtype=np.int64),
        }
    )
    dataset = pd.concat([dataset, features_df, profile.reset_index(drop=True)], axis=1)

    summary = {
        "n_cycles": n_cycles,
        "n_sensors": len(SENSOR_SPECS),
        "n_features": len(features_df.columns),
        "n_condition_blocks": int(dataset["block_id"].nunique()),
        "feature_columns": list(features_df.columns),
        "target_distributions": {
            col: {int(k): int(v) for k, v in profile[col].value_counts().sort_index().items()}
            for col in TARGET_COLUMNS
        },
        "sensor_audit": sensor_audit,
    }
    return dataset, summary


def split_and_scale(
    dataset: pd.DataFrame,
    feature_columns: list[str],
    target_column: str = "internal_pump_leakage",
    n_splits: int = 5,
    random_state: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame, StandardScaler, dict[str, Any]]:
    """Create a leakage-free group-stratified train/test split and fit scaler on train only."""
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
    folds = list(splitter.split(dataset[feature_columns], dataset[target_column], dataset["block_id"]))

    # Select the fold whose test size is closest to 1 / n_splits (20%)
    target_ratio = 1.0 / n_splits
    best_train_idx, best_test_idx = min(
        folds,
        key=lambda pair: abs((len(pair[1]) / len(dataset)) - target_ratio),
    )

    train_df = dataset.iloc[best_train_idx].copy().reset_index(drop=True)
    test_df = dataset.iloc[best_test_idx].copy().reset_index(drop=True)

    # Fit scaler strictly on training features to prevent distribution leakage
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(train_df[feature_columns])
    X_test_scaled = scaler.transform(test_df[feature_columns])

    train_scaled_df = train_df.copy()
    train_scaled_df[feature_columns] = X_train_scaled
    test_scaled_df = test_df.copy()
    test_scaled_df[feature_columns] = X_test_scaled

    overlap_blocks = set(train_df["block_id"]).intersection(set(test_df["block_id"]))
    split_info = {
        "primary_target": target_column,
        "split_strategy": f"StratifiedGroupKFold(n_splits={n_splits}, group=block_id)",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "train_ratio": round(len(train_df) / len(dataset), 4),
        "test_ratio": round(len(test_df) / len(dataset), 4),
        "train_blocks": int(train_df["block_id"].nunique()),
        "test_blocks": int(test_df["block_id"].nunique()),
        "overlapping_blocks": len(overlap_blocks),
        "train_class_distribution": {
            int(k): int(v)
            for k, v in train_df[target_column].value_counts().sort_index().items()
        },
        "test_class_distribution": {
            int(k): int(v)
            for k, v in test_df[target_column].value_counts().sort_index().items()
        },
    }
    return train_df, test_df, train_scaled_df, test_scaled_df, scaler, split_info


def run_pipeline(data_dir: Path, download: bool = False, force_download: bool = False) -> dict[str, Any]:
    """Execute the full reproducible preprocessing pipeline."""
    raw_dir = data_dir / "raw"
    if download or not (raw_dir / "profile.txt").exists():
        raw_dir = download_and_extract_dataset(data_dir, force=force_download)

    processed_dir = data_dir / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)

    dataset, summary = build_feature_dataset(raw_dir)
    feature_columns = summary["feature_columns"]

    train_df, test_df, train_scaled_df, test_scaled_df, scaler, split_info = split_and_scale(
        dataset,
        feature_columns=feature_columns,
        target_column="internal_pump_leakage",
    )
    summary["split_info"] = split_info

    dataset.to_csv(processed_dir / "cycle_features.csv", index=False)
    train_df.to_csv(processed_dir / "train.csv", index=False)
    test_df.to_csv(processed_dir / "test.csv", index=False)
    train_scaled_df.to_csv(processed_dir / "train_scaled.csv", index=False)
    test_scaled_df.to_csv(processed_dir / "test_scaled.csv", index=False)
    joblib.dump(scaler, processed_dir / "feature_scaler.joblib")

    with (processed_dir / "preprocessing_summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Preprocess UCI Hydraulic Systems dataset into leakage-free cycle features."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "data",
        help="Path containing raw/ and processed/ dataset directories.",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download dataset from official UCI source if missing.",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Re-download and re-extract dataset even if raw files exist.",
    )
    args = parser.parse_args()

    summary = run_pipeline(
        data_dir=args.data_dir,
        download=args.download,
        force_download=args.force_download,
    )
    print(
        json.dumps(
            {
                "n_cycles": summary["n_cycles"],
                "n_sensors": summary["n_sensors"],
                "n_features": summary["n_features"],
                "n_condition_blocks": summary["n_condition_blocks"],
                "split_info": summary["split_info"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
