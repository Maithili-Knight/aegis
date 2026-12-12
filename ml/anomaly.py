"""Industrial sensor data validation and unsupervised Isolation Forest anomaly detection
for AEGIS hydraulic pump telemetry.

Architecture:
1. Deterministic Sensor Data Validation (`validate_sensor_payload`):
   Detects missing values, non-numeric/infinite values, physical range violations,
   delayed/stale timestamps, and insufficient sensor history independently of ML.
2. Unsupervised ML Anomaly Detection (`IsolationForest` fitted on normal train cycles):
   Scores valid multivariate pump telemetry against healthy operating baselines
   (`internal_pump_leakage == 0` in train.csv) without touching test data.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Union

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

# Canonical 26 non-redundant pump-circuit features selected in Day 2 EDA
PUMP_ANOMALY_FEATURES: tuple[str, ...] = (
    "SE_rms",
    "FS1_mean",
    "SE_std",
    "EPS1_rms",
    "SE_max",
    "FS1_std",
    "PS3_rms",
    "PS1_max",
    "PS2_cv",
    "PS2_max",
    "PS1_min",
    "PS3_cv",
    "FS1_max",
    "PS1_cv",
    "PS2_std",
    "EPS1_max",
    "PS1_std",
    "VS1_min",
    "EPS1_range",
    "VS1_mean",
    "PS3_std",
    "PS3_max",
    "PS2_mean",
    "VS1_cv",
    "VS1_max",
    "VS1_range",
)

# Physical transducer bounds aligned with backend/app/utils/sensor_specs.py
SENSOR_PHYSICAL_BOUNDS: dict[str, dict[str, Any]] = {
    "PS1": {"unit": "bar", "min": 0.0, "max": 400.0},
    "PS2": {"unit": "bar", "min": 0.0, "max": 400.0},
    "PS3": {"unit": "bar", "min": 0.0, "max": 100.0},
    "EPS1": {"unit": "W", "min": 0.0, "max": 50000.0},
    "FS1": {"unit": "l/min", "min": 0.0, "max": 500.0},
    "VS1": {"unit": "mm/s", "min": 0.0, "max": 100.0},
    "SE": {"unit": "%", "min": 0.0, "max": 105.0},
}

NON_NEGATIVE_UNBOUNDED_STATS = frozenset({"std", "range", "cv"})


def _parse_utc_timestamp(raw_ts: Any) -> Optional[datetime]:
    if raw_ts is None:
        return None
    if isinstance(raw_ts, datetime):
        return raw_ts.replace(tzinfo=timezone.utc) if raw_ts.tzinfo is None else raw_ts.astimezone(timezone.utc)
    if not isinstance(raw_ts, str) or not raw_ts.strip():
        raise ValueError("Timestamp must be a valid ISO-8601 string or datetime.")
    text = raw_ts.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _extract_feature_dict(
    sensor_features: Union[dict[str, Any], pd.Series, pd.DataFrame],
) -> dict[str, Any]:
    if isinstance(sensor_features, dict):
        return dict(sensor_features)
    if isinstance(sensor_features, pd.Series):
        return sensor_features.to_dict()
    if isinstance(sensor_features, pd.DataFrame):
        if len(sensor_features) != 1:
            raise ValueError(
                f"detect_anomaly expects a single cycle/observation, got {len(sensor_features)} rows."
            )
        return sensor_features.iloc[0].to_dict()
    raise TypeError("sensor_features must be a dict, pandas.Series, or single-row DataFrame.")


def validate_sensor_payload(
    feature_dict: dict[str, Any],
    timestamp: Optional[Any] = None,
    reference_time: Optional[datetime] = None,
    max_staleness_seconds: float = 300.0,
    history_count: Optional[int] = None,
    min_history_cycles: int = 1,
) -> dict[str, Any]:
    """Layer 1: Deterministic sensor quality, range, staleness, and history validation.

    Kept strictly separate from ML anomaly detection so data-quality issues are never
    misreported as equipment degradation.
    """
    # 1. Insufficient history check
    effective_history = history_count if history_count is not None else feature_dict.get("history_count")
    if effective_history is not None:
        if isinstance(effective_history, bool) or not isinstance(effective_history, (int, float)):
            return {
                "valid": False,
                "anomaly_type": "INSUFFICIENT_HISTORY",
                "affected_sensors": [],
                "explanation": "Invalid history_count metadata; cannot verify telemetry history window.",
            }
        if int(effective_history) < min_history_cycles:
            return {
                "valid": False,
                "anomaly_type": "INSUFFICIENT_HISTORY",
                "affected_sensors": [],
                "explanation": (
                    f"Insufficient sensor history ({int(effective_history)} cycle(s) available, "
                    f"minimum {min_history_cycles} required) to evaluate operational behavior reliably."
                ),
            }

    # 2. Check missing, non-numeric, infinite, and out-of-physical-range values
    missing_features: list[str] = []
    invalid_features: list[str] = []
    invalid_reasons: list[str] = []

    for feat in PUMP_ANOMALY_FEATURES:
        if feat not in feature_dict or feature_dict[feat] is None:
            missing_features.append(feat)
            continue

        raw_val = feature_dict[feat]
        if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float, np.number)):
            invalid_features.append(feat)
            invalid_reasons.append(f"{feat} is non-numeric ({raw_val!r})")
            continue

        val = float(raw_val)
        if not math.isfinite(val):
            if math.isnan(val):
                missing_features.append(feat)
            else:
                invalid_features.append(feat)
                invalid_reasons.append(f"{feat} is non-finite ({val})")
            continue

        sensor, stat = feat.split("_", 1)
        bounds = SENSOR_PHYSICAL_BOUNDS[sensor]
        if stat in NON_NEGATIVE_UNBOUNDED_STATS:
            if val < 0.0:
                invalid_features.append(feat)
                invalid_reasons.append(f"{feat}={val} cannot be negative")
        elif stat == "rms":
            if val < 0.0 or val > bounds["max"]:
                invalid_features.append(feat)
                invalid_reasons.append(
                    f"{feat}={val} outside [0.0, {bounds['max']}] {bounds['unit']}"
                )
        else:
            if val < bounds["min"] or val > bounds["max"]:
                invalid_features.append(feat)
                invalid_reasons.append(
                    f"{feat}={val} outside [{bounds['min']}, {bounds['max']}] {bounds['unit']}"
                )

    if invalid_features:
        affected_sensors = sorted({f.split("_", 1)[0] for f in invalid_features})
        return {
            "valid": False,
            "anomaly_type": "INVALID_PHYSICAL_RANGE",
            "affected_sensors": affected_sensors,
            "explanation": (
                "Sensor validation rejected physically invalid readings ("
                + "; ".join(invalid_reasons[:4])
                + "). Check transducer wiring/calibration; this is a data-quality fault rather than confirmed equipment failure."
            ),
        }

    if missing_features:
        affected_sensors = sorted({f.split("_", 1)[0] for f in missing_features})
        return {
            "valid": False,
            "anomaly_type": "MISSING_DATA",
            "affected_sensors": affected_sensors,
            "explanation": (
                f"Missing or NaN telemetry detected across {len(missing_features)} feature(s) "
                f"from sensor(s) {', '.join(affected_sensors)}. Verify sensor acquisition link."
            ),
        }

    # 3. Stale / delayed timestamp check
    ts_raw = timestamp if timestamp is not None else feature_dict.get("timestamp")
    age_seconds: Optional[float] = None
    if feature_dict.get("age_seconds") is not None:
        age_seconds = float(feature_dict["age_seconds"])
    elif ts_raw is not None:
        try:
            parsed_ts = _parse_utc_timestamp(ts_raw)
        except ValueError as exc:
            return {
                "valid": False,
                "anomaly_type": "STALE_DATA",
                "affected_sensors": [],
                "explanation": f"Unparseable telemetry timestamp: {exc}",
            }
        ref = reference_time or datetime.now(timezone.utc)
        if ref.tzinfo is None:
            ref = ref.replace(tzinfo=timezone.utc)
        age_seconds = (ref.astimezone(timezone.utc) - parsed_ts).total_seconds()

    if age_seconds is not None and age_seconds > max_staleness_seconds:
        return {
            "valid": False,
            "anomaly_type": "STALE_DATA",
            "affected_sensors": [],
            "explanation": (
                f"Delayed or stale sensor telemetry detected (age={age_seconds:.1f}s > "
                f"{max_staleness_seconds:.1f}s threshold). Readings may reflect past state rather than live condition."
            ),
        }

    return {"valid": True, "anomaly_type": "VALID", "affected_sensors": [], "explanation": ""}


def train_anomaly_detector(
    processed_dir: Path,
    models_dir: Path,
    model_version: str = "v1.0.0",
    contamination: float = 0.05,
    random_state: int = 42,
) -> dict[str, Any]:
    """Train IsolationForest strictly on normal training cycles (internal_pump_leakage == 0)."""
    train_df = pd.read_csv(processed_dir / "train.csv")
    test_df = pd.read_csv(processed_dir / "test.csv")

    if set(train_df["block_id"]).intersection(set(test_df["block_id"])):
        raise ValueError("Block leakage detected between train.csv and test.csv.")

    # Normal operating cohort strictly from training split (never test.csv)
    normal_train = train_df[train_df["internal_pump_leakage"] == 0]
    X_normal = normal_train[list(PUMP_ANOMALY_FEATURES)].copy()

    scaler = RobustScaler()
    X_scaled = scaler.fit_transform(X_normal)

    iso_forest = IsolationForest(
        n_estimators=200,
        contamination=contamination,
        random_state=random_state,
        n_jobs=-1,
    )
    iso_forest.fit(X_scaled)

    # Per-feature normal reference statistics for interpretable deviation ranking
    baseline_stats: dict[str, dict[str, float]] = {}
    for feat in PUMP_ANOMALY_FEATURES:
        col = X_normal[feat].to_numpy(dtype=float)
        med = float(np.median(col))
        mad = float(np.median(np.abs(col - med)))
        std = float(np.std(col, ddof=0))
        baseline_stats[feat] = {
            "median": med,
            "scale": max(1.4826 * mad, std, 1e-6),
            "p05": float(np.percentile(col, 5)),
            "p95": float(np.percentile(col, 95)),
        }

    version_dir = models_dir / model_version
    version_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = version_dir / "isolation_forest_anomaly.joblib"

    bundle = {
        "model_version": model_version,
        "algorithm": "IsolationForest",
        "feature_names": list(PUMP_ANOMALY_FEATURES),
        "contamination": contamination,
        "trained_on_rows": int(len(X_normal)),
        "trained_on_blocks": int(normal_train["block_id"].nunique()),
        "scaler": scaler,
        "model": iso_forest,
        "baseline_stats": baseline_stats,
    }
    joblib.dump(bundle, artifact_path)

    # Audit score distribution on train vs held-out test (evaluation only)
    def _eval_split(df: pd.DataFrame) -> dict[str, Any]:
        X_s = scaler.transform(df[list(PUMP_ANOMALY_FEATURES)])
        scores = iso_forest.decision_function(X_s)
        preds = iso_forest.predict(X_s) == -1
        out: dict[str, Any] = {}
        for cls in (0, 1, 2):
            mask = (df["internal_pump_leakage"] == cls).to_numpy()
            out[f"class_{cls}"] = {
                "count": int(mask.sum()),
                "flagged_rate": round(float(preds[mask].mean()), 4),
                "mean_decision_score": round(float(scores[mask].mean()), 4),
            }
        steady_normal = ((df["internal_pump_leakage"] == 0) & (df["stable_flag"] == 0)).to_numpy()
        if steady_normal.any():
            out["steady_normal_false_alarm_rate"] = round(float(preds[steady_normal].mean()), 4)
        return out

    return {
        "artifact_path": str(artifact_path),
        "trained_on_rows": int(len(X_normal)),
        "trained_on_blocks": int(normal_train["block_id"].nunique()),
        "feature_count": len(PUMP_ANOMALY_FEATURES),
        "train_cohort_audit": _eval_split(train_df),
        "held_out_test_audit": _eval_split(test_df),
    }


@lru_cache(maxsize=4)
def load_anomaly_bundle(
    models_dir_str: Optional[str] = None,
    model_version: str = "v1.0.0",
) -> dict[str, Any]:
    default_models = Path(__file__).resolve().parent / "models"
    models_dir = Path(models_dir_str) if models_dir_str else default_models
    return joblib.load(models_dir / model_version / "isolation_forest_anomaly.joblib")


def _normalize_anomaly_score(raw_decision_score: float) -> float:
    """Map IsolationForest decision_function (negative=anomalous) to [0, 1] severity."""
    prob_like = 1.0 / (1.0 + math.exp(10.0 * raw_decision_score))
    return round(float(prob_like), 4)


def detect_anomaly(
    sensor_features: Union[dict[str, Any], pd.Series, pd.DataFrame],
    timestamp: Optional[Any] = None,
    reference_time: Optional[datetime] = None,
    max_staleness_seconds: float = 300.0,
    history_count: Optional[int] = None,
    min_history_cycles: int = 1,
    models_dir: Optional[Path] = None,
    model_version: str = "v1.0.0",
) -> dict[str, Any]:
    """Validate sensor telemetry and run Isolation Forest anomaly scoring."""
    feature_dict = _extract_feature_dict(sensor_features)

    # Layer 1: Deterministic sensor data validation (separate from ML)
    validation = validate_sensor_payload(
        feature_dict=feature_dict,
        timestamp=timestamp,
        reference_time=reference_time,
        max_staleness_seconds=max_staleness_seconds,
        history_count=history_count,
        min_history_cycles=min_history_cycles,
    )
    if not validation["valid"]:
        return {
            "is_anomaly": True,
            "anomaly_score": 1.0,
            "raw_decision_score": None,
            "anomaly_type": validation["anomaly_type"],
            "affected_sensors": validation["affected_sensors"],
            "validation_passed": False,
            "explanation": validation["explanation"],
        }

    # Layer 2: Unsupervised Isolation Forest scoring on validated numeric features
    bundle = load_anomaly_bundle(
        models_dir_str=str(models_dir) if models_dir else None,
        model_version=model_version,
    )
    feature_names: list[str] = bundle["feature_names"]
    X_df = pd.DataFrame([{f: float(feature_dict[f]) for f in feature_names}])
    X_scaled = bundle["scaler"].transform(X_df)

    raw_score = float(bundle["model"].decision_function(X_scaled)[0])
    is_ml_anomaly = int(bundle["model"].predict(X_scaled)[0]) == -1
    normalized_score = _normalize_anomaly_score(raw_score)

    # Compute per-feature robust deviations from normal training baseline
    deviations: list[tuple[str, float, float]] = []
    for feat in feature_names:
        val = float(feature_dict[feat])
        stats = bundle["baseline_stats"][feat]
        z_dev = abs(val - stats["median"]) / stats["scale"]
        deviations.append((feat, z_dev, val))
    deviations.sort(key=lambda item: item[1], reverse=True)

    significant = [d for d in deviations if d[1] >= 2.5]
    if is_ml_anomaly:
        top_devs = significant[:4] if significant else deviations[:3]
        affected_sensors = sorted({d[0].split("_", 1)[0] for d in top_devs})
        dev_summary = ", ".join(f"{f}={v:.3f} ({z:.1f}x normal scale)" for f, z, v in top_devs)
        explanation = (
            f"Unsupervised Isolation Forest flagged an operating anomaly "
            f"(anomaly_score={normalized_score:.3f}, decision={raw_score:+.4f}). "
            f"Largest deviations from healthy pump baseline: {dev_summary}. "
            f"Note: an anomaly indicates unusual sensor behavior and is not automatically a confirmed equipment failure."
        )
        anomaly_type = "ML_BEHAVIORAL_ANOMALY"
    else:
        affected_sensors = []
        explanation = (
            f"Sensor telemetry is within the learned normal hydraulic pump operating envelope "
            f"(anomaly_score={normalized_score:.3f}, decision={raw_score:+.4f})."
        )
        anomaly_type = "NORMAL"

    return {
        "is_anomaly": is_ml_anomaly,
        "anomaly_score": normalized_score,
        "raw_decision_score": round(raw_score, 6),
        "anomaly_type": anomaly_type,
        "affected_sensors": affected_sensors,
        "validation_passed": True,
        "explanation": explanation,
    }


def main() -> None:
    ml_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Train AEGIS Isolation Forest anomaly detector.")
    parser.add_argument("--processed-dir", type=Path, default=ml_dir / "data" / "processed")
    parser.add_argument("--models-dir", type=Path, default=ml_dir / "models")
    parser.add_argument("--model-version", default="v1.0.0")
    parser.add_argument("--contamination", type=float, default=0.05)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    audit = train_anomaly_detector(
        processed_dir=args.processed_dir,
        models_dir=args.models_dir,
        model_version=args.model_version,
        contamination=args.contamination,
        random_state=args.seed,
    )
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
