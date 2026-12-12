"""SHAP Explainable AI integration for AEGIS internal_pump_leakage predictions.

Provides:
- Global feature importance via TreeExplainer on the selected trained model
- Local prediction explanation via reusable `explain_prediction(input_features)`
- Summary and per-class waterfall visualizations
"""

from __future__ import annotations

import argparse
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Union

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap

from ml.preprocessing_pipeline import (
    ENGINEERED_FEATURES,
    PRIMARY_TARGET,
    extract_model_inputs,
)

CLASS_DESCRIPTIONS: dict[int, str] = {
    0: "No Leakage (Healthy Pump)",
    1: "Weak Internal Pump Leakage",
    2: "Severe Internal Pump Leakage",
}

SENSOR_DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "PS1": ("Primary Circuit Pressure 1", "bar"),
    "PS2": ("Primary Circuit Pressure 2", "bar"),
    "PS3": ("Return / Low-Side Pressure 3", "bar"),
    "PS4": ("Branch Pressure 4", "bar"),
    "PS5": ("Cooling Line Pressure 5", "bar"),
    "PS6": ("Cooling Line Pressure 6", "bar"),
    "EPS1": ("Electric Motor Power", "W"),
    "FS1": ("Primary Volume Flow", "l/min"),
    "FS2": ("Cooling Volume Flow", "l/min"),
    "TS1": ("Oil Temperature 1", "C"),
    "TS2": ("Oil Temperature 2", "C"),
    "TS3": ("Oil Temperature 3", "C"),
    "TS4": ("Oil Temperature 4", "C"),
    "VS1": ("Pump Vibration", "mm/s"),
    "CE": ("Virtual Cooling Efficiency", "%"),
    "CP": ("Virtual Cooling Power", "kW"),
    "SE": ("Pump Efficiency Factor", "%"),
}


def _describe_feature(feature_name: str) -> str:
    parts = feature_name.split("_", 1)
    sensor = parts[0]
    stat = parts[1] if len(parts) > 1 else ""
    qty, unit = SENSOR_DESCRIPTIONS.get(sensor, (sensor, ""))
    stat_label = {
        "mean": "cycle mean",
        "std": "cycle std",
        "min": "cycle min",
        "max": "cycle max",
        "rms": "cycle RMS",
        "range": "cycle range",
        "cv": "cycle CV",
    }.get(stat, stat)
    unit_str = f" ({unit})" if unit else ""
    return f"{qty} {stat_label}{unit_str}"


@lru_cache(maxsize=4)
def load_explainer_bundle(
    models_dir_str: Optional[str] = None,
    model_version: Optional[str] = None,
) -> dict[str, Any]:
    """Load the active versioned model pipeline and construct its SHAP TreeExplainer."""
    default_models_dir = Path(__file__).resolve().parent / "models"
    models_dir = Path(models_dir_str) if models_dir_str else default_models_dir

    registry = json.loads((models_dir / "model_registry.json").read_text(encoding="utf-8"))
    version = model_version or registry["active_version"]
    version_dir = models_dir / version
    train_meta = json.loads((version_dir / "training_metadata.json").read_text(encoding="utf-8"))

    model_name = train_meta["recommended_model"]
    pipeline = joblib.load(version_dir / f"{model_name}.joblib")
    preprocessor = pipeline.named_steps["preprocessor"]
    classifier = pipeline.named_steps["classifier"]
    explainer = shap.TreeExplainer(classifier)

    return {
        "model_version": version,
        "model_name": model_name,
        "pipeline": pipeline,
        "preprocessor": preprocessor,
        "classifier": classifier,
        "explainer": explainer,
        "selected_features": list(train_meta["selected_features"]),
    }


def _coerce_single_input(input_features: Union[dict[str, Any], pd.Series, pd.DataFrame]) -> pd.DataFrame:
    """Convert a dict, Series, or 1-row DataFrame into the 119-feature schema."""
    if isinstance(input_features, dict):
        row = {col: input_features.get(col, np.nan) for col in ENGINEERED_FEATURES}
        return pd.DataFrame([row])
    if isinstance(input_features, pd.Series):
        row = {col: input_features.get(col, np.nan) for col in ENGINEERED_FEATURES}
        return pd.DataFrame([row])
    if isinstance(input_features, pd.DataFrame):
        if len(input_features) != 1:
            raise ValueError(
                f"explain_prediction expects exactly 1 observation, got {len(input_features)}."
            )
        missing = [c for c in ENGINEERED_FEATURES if c not in input_features.columns]
        if missing:
            raise ValueError(f"Input DataFrame missing engineered features: {missing[:5]}")
        return input_features[list(ENGINEERED_FEATURES)].copy()
    raise TypeError(
        "input_features must be a dict, pandas.Series, or single-row pandas.DataFrame."
    )


def _format_diagnostic_summary(
    predicted_class: int,
    probabilities: dict[str, float],
    top_contributions: list[dict[str, Any]],
) -> str:
    label = CLASS_DESCRIPTIONS[predicted_class]
    prob_pct = probabilities[str(predicted_class)] * 100.0

    supporting = [c for c in top_contributions if c["direction"] == "positive"][:3]
    opposing = [c for c in top_contributions if c["direction"] == "negative"][:2]

    def _fmt(item: dict[str, Any]) -> str:
        return (
            f"{item['feature']} ({item['physical_quantity']} = {item['value']:.3f}, "
            f"SHAP {item['shap_contribution']:+.3f})"
        )

    parts = [
        f"Model predicted class {predicted_class} ({label}) with {prob_pct:.1f}% probability."
    ]
    if supporting:
        parts.append(
            "Top features shifting the prediction toward this class: "
            + "; ".join(_fmt(c) for c in supporting)
            + "."
        )
    if opposing:
        parts.append(
            "Counteracting features shifting confidence away from this class: "
            + "; ".join(_fmt(c) for c in opposing)
            + "."
        )
    parts.append(
        "Note: SHAP values quantify feature associations with the model output and do not imply physical causality."
    )
    return " ".join(parts)


def explain_prediction(
    input_features: Union[dict[str, Any], pd.Series, pd.DataFrame],
    top_k: int = 8,
    target_class: Optional[int] = None,
    models_dir: Optional[Path] = None,
    model_version: Optional[str] = None,
) -> dict[str, Any]:
    """Compute actual model prediction and SHAP feature-contribution explanation."""
    bundle = load_explainer_bundle(
        models_dir_str=str(models_dir) if models_dir else None,
        model_version=model_version,
    )
    pipeline = bundle["pipeline"]
    preprocessor = bundle["preprocessor"]
    explainer = bundle["explainer"]

    X_raw = _coerce_single_input(input_features)
    X_proc = preprocessor.transform(X_raw)

    pred_class = int(pipeline.predict(X_raw)[0])
    proba_arr = pipeline.predict_proba(X_raw)[0]
    probabilities = {str(i): round(float(proba_arr[i]), 6) for i in range(len(proba_arr))}

    explained_class = pred_class if target_class is None else int(target_class)
    if explained_class not in (0, 1, 2):
        raise ValueError("target_class must be 0, 1, or 2.")

    sv = explainer(X_proc)
    feature_names = list(X_proc.columns)
    feature_values = X_proc.iloc[0].to_numpy(dtype=float)
    shap_vals = np.asarray(sv.values[0, :, explained_class], dtype=float)
    base_value = float(sv.base_values[0, explained_class])

    ranked_indices = np.argsort(np.abs(shap_vals))[::-1]
    top_contributions: list[dict[str, Any]] = []
    for idx in ranked_indices[:top_k]:
        feat = feature_names[int(idx)]
        val = float(feature_values[int(idx)])
        contrib = float(shap_vals[int(idx)])
        top_contributions.append(
            {
                "feature": feat,
                "sensor": feat.split("_", 1)[0],
                "physical_quantity": _describe_feature(feat),
                "value": round(val, 6),
                "shap_contribution": round(contrib, 6),
                "abs_shap_contribution": round(abs(contrib), 6),
                "direction": "positive" if contrib >= 0 else "negative",
            }
        )

    explanation_text = _format_diagnostic_summary(
        predicted_class=explained_class,
        probabilities=probabilities,
        top_contributions=top_contributions,
    )

    return {
        "model_version": bundle["model_version"],
        "model_name": bundle["model_name"],
        "predicted_class": pred_class,
        "predicted_label": CLASS_DESCRIPTIONS[pred_class],
        "explained_class": explained_class,
        "probabilities": probabilities,
        "base_value_log_odds": round(base_value, 6),
        "output_log_odds": round(float(base_value + shap_vals.sum()), 6),
        "top_features": top_contributions,
        "explanation": explanation_text,
        "_shap_explanation": shap.Explanation(
            values=shap_vals,
            base_values=base_value,
            data=feature_values,
            feature_names=feature_names,
        ),
    }


def generate_shap_reports(
    processed_dir: Path,
    models_dir: Path,
    reports_dir: Path,
    model_version: Optional[str] = None,
) -> dict[str, Any]:
    """Compute global SHAP importance on train.csv and validate class 0/1/2 test waterfalls."""
    bundle = load_explainer_bundle(
        models_dir_str=str(models_dir),
        model_version=model_version,
    )
    preprocessor = bundle["preprocessor"]
    explainer = bundle["explainer"]
    pipeline = bundle["pipeline"]

    train_df = pd.read_csv(processed_dir / "train.csv")
    test_df = pd.read_csv(processed_dir / "test.csv")

    X_train_raw, _, _ = extract_model_inputs(train_df, PRIMARY_TARGET)
    X_train_proc = preprocessor.transform(X_train_raw)

    # Global SHAP importance computed strictly on training set
    sv_train = explainer(X_train_proc)
    shap_3d = np.asarray(sv_train.values, dtype=float)  # (n_train, n_features, 3)

    mean_abs_per_class = np.mean(np.abs(shap_3d), axis=0)  # (n_features, 3)
    mean_abs_overall = np.mean(mean_abs_per_class, axis=1)

    feature_names = list(X_train_proc.columns)
    importance_df = pd.DataFrame(
        {
            "feature": feature_names,
            "sensor": [f.split("_", 1)[0] for f in feature_names],
            "stat": [f.split("_", 1)[1] for f in feature_names],
            "physical_quantity": [_describe_feature(f) for f in feature_names],
            "mean_abs_shap_overall": np.round(mean_abs_overall, 6),
            "mean_abs_shap_class_0": np.round(mean_abs_per_class[:, 0], 6),
            "mean_abs_shap_class_1": np.round(mean_abs_per_class[:, 1], 6),
            "mean_abs_shap_class_2": np.round(mean_abs_per_class[:, 2], 6),
        }
    ).sort_values("mean_abs_shap_overall", ascending=False).reset_index(drop=True)
    importance_df.insert(0, "rank", np.arange(1, len(importance_df) + 1))

    reports_dir.mkdir(parents=True, exist_ok=True)
    figures_dir = reports_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    importance_df.to_csv(reports_dir / "feature_importance.csv", index=False)

    # Generate 2-panel SHAP Summary Plot: Global Bar + Severe Leakage Beeswarm
    fig = plt.figure(figsize=(15, 6.5))
    ax1 = fig.add_subplot(1, 2, 1)
    top15 = importance_df.head(15).iloc[::-1]
    y_pos = np.arange(len(top15))
    ax1.barh(y_pos, top15["mean_abs_shap_class_0"], label="Class 0 (Healthy)", color="#10b981")
    ax1.barh(
        y_pos,
        top15["mean_abs_shap_class_1"],
        left=top15["mean_abs_shap_class_0"],
        label="Class 1 (Weak)",
        color="#f59e0b",
    )
    ax1.barh(
        y_pos,
        top15["mean_abs_shap_class_2"],
        left=top15["mean_abs_shap_class_0"] + top15["mean_abs_shap_class_1"],
        label="Class 2 (Severe)",
        color="#ef4444",
    )
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(top15["feature"], fontsize=9)
    ax1.set_xlabel("Mean |SHAP Value| (Log-Odds Impact)")
    ax1.set_title("Global Top 15 Features by Mean |SHAP| (Train Set)")
    ax1.legend(loc="lower right", fontsize=8)

    plt.subplot(1, 2, 2)
    shap_class2_exp = shap.Explanation(
        values=shap_3d[:, :, 2],
        base_values=sv_train.base_values[:, 2],
        data=X_train_proc.to_numpy(),
        feature_names=feature_names,
    )
    shap.plots.beeswarm(shap_class2_exp, max_display=15, show=False)
    plt.title("Severe Leakage (Class 2) SHAP Summary Beeswarm")

    plt.tight_layout()
    plt.savefig(reports_dir / "shap_summary.png", dpi=150, bbox_inches="tight")
    plt.close("all")

    # Validate local explanations and generate waterfall plots for all 3 classes on test.csv
    X_test_raw, y_test, _ = extract_model_inputs(test_df, PRIMARY_TARGET)
    test_preds = pipeline.predict(X_test_raw)

    class_examples: dict[str, Any] = {}
    for cls in (0, 1, 2):
        # Prefer correctly predicted steady-state test cycle when available
        candidates = test_df[
            (y_test == cls) & (test_preds == cls) & (test_df["stable_flag"] == 0)
        ]
        if candidates.empty:
            candidates = test_df[(y_test == cls) & (test_preds == cls)]
        sample_row = candidates.iloc[0]

        exp_result = explain_prediction(
            sample_row,
            top_k=8,
            target_class=cls,
            models_dir=models_dir,
            model_version=bundle["model_version"],
        )
        shap_obj = exp_result.pop("_shap_explanation")

        waterfall_path = figures_dir / f"shap_waterfall_class_{cls}.png"
        plt.figure(figsize=(9, 5.5))
        shap.plots.waterfall(shap_obj, max_display=10, show=False)
        plt.title(
            f"Class {cls} ({CLASS_DESCRIPTIONS[cls]}) — cycle_id={int(sample_row['cycle_id'])}",
            fontsize=11,
        )
        plt.tight_layout()
        plt.savefig(waterfall_path, dpi=150, bbox_inches="tight")
        plt.close("all")

        class_examples[str(cls)] = {
            "cycle_id": int(sample_row["cycle_id"]),
            "block_id": int(sample_row["block_id"]),
            "true_label": cls,
            "waterfall_plot": str(waterfall_path.relative_to(reports_dir)),
            **exp_result,
        }

    return {
        "model_version": bundle["model_version"],
        "model_name": bundle["model_name"],
        "global_top_10": importance_df.head(10).to_dict(orient="records"),
        "class_examples": class_examples,
    }


def main() -> None:
    ml_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Generate SHAP explanations for AEGIS.")
    parser.add_argument("--processed-dir", type=Path, default=ml_dir / "data" / "processed")
    parser.add_argument("--models-dir", type=Path, default=ml_dir / "models")
    parser.add_argument("--reports-dir", type=Path, default=ml_dir / "reports")
    parser.add_argument("--model-version", default=None)
    args = parser.parse_args()

    result = generate_shap_reports(
        processed_dir=args.processed_dir,
        models_dir=args.models_dir,
        reports_dir=args.reports_dir,
        model_version=args.model_version,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
