"""Independent evaluation and error-analysis audit for AEGIS pump leakage models.

Evaluates trained versioned models on the untouched held-out test split across:
1. Overall test cycles
2. Steady-state operating cycles (stable_flag == 0)
3. Unstable warm-up cycles (stable_flag == 1)

Also audits train-vs-CV-vs-test overfitting gaps, block/feature leakage,
and row-level severe-leakage false negatives without modifying test data.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

from ml.preprocessing_pipeline import (
    FORBIDDEN_FEATURE_COLUMNS,
    PRIMARY_TARGET,
    extract_model_inputs,
    verify_engineered_features,
    verify_leakage_free_split,
)

CLASS_LABELS = (0, 1, 2)
CLASS_NAMES = ("No Leakage (0)", "Weak Leakage (1)", "Severe Leakage (2)")


def _slice_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    """Compute standardized audit metrics and sklearn classification_report for a slice."""
    present_labels = sorted(set(y_true.tolist()).union(set(y_pred.tolist())))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true,
        y_pred,
        labels=list(CLASS_LABELS),
        average=None,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(CLASS_LABELS))
    report_dict = classification_report(
        y_true,
        y_pred,
        labels=list(CLASS_LABELS),
        target_names=list(CLASS_NAMES),
        output_dict=True,
        zero_division=0,
    )

    # Note: macro averages over present labels vs all 3 labels are both informative when
    # unstable warm-up slices contain only a subset of classes.
    macro_f1_present = float(
        f1_score(y_true, y_pred, labels=present_labels, average="macro", zero_division=0)
    )

    return {
        "n_samples": int(len(y_true)),
        "present_true_classes": {
            int(k): int(v) for k, v in pd.Series(y_true).value_counts().sort_index().items()
        },
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_precision_3class": round(float(np.mean(precision)), 4),
        "macro_recall_3class": round(float(np.mean(recall)), 4),
        "macro_f1_3class": round(float(f1_score(y_true, y_pred, labels=list(CLASS_LABELS), average="macro", zero_division=0)), 4),
        "macro_f1_present_classes": round(macro_f1_present, 4),
        "per_class": {
            str(cls): {
                "precision": round(float(precision[idx]), 4),
                "recall": round(float(recall[idx]), 4),
                "f1": round(float(f1[idx]), 4),
                "support": int(support[idx]),
            }
            for idx, cls in enumerate(CLASS_LABELS)
        },
        "severe_leakage_recall": round(float(recall[2]), 4) if support[2] > 0 else None,
        "confusion_matrix": cm.tolist(),
        "classification_report": report_dict,
    }


def _collect_error_analysis(
    test_df: pd.DataFrame,
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: np.ndarray,
) -> dict[str, Any]:
    """Build detailed error breakdown for misclassified cycles."""
    mismatch_mask = y_true != y_pred
    error_indices = np.where(mismatch_mask)[0]

    error_records: list[dict[str, Any]] = []
    for idx in error_indices:
        row = test_df.iloc[int(idx)]
        error_records.append(
            {
                "test_row_index": int(idx),
                "cycle_id": int(row["cycle_id"]),
                "block_id": int(row["block_id"]),
                "stable_flag": int(row["stable_flag"]),
                "cooler_condition": int(row["cooler_condition"]),
                "valve_condition": int(row["valve_condition"]),
                "hydraulic_accumulator": int(row["hydraulic_accumulator"]),
                "true_label": int(y_true[idx]),
                "predicted_label": int(y_pred[idx]),
                "prob_0": round(float(y_proba[idx, 0]), 4),
                "prob_1": round(float(y_proba[idx, 1]), 4),
                "prob_2": round(float(y_proba[idx, 2]), 4),
                "SE_rms": round(float(row["SE_rms"]), 4),
                "FS1_mean": round(float(row["FS1_mean"]), 4),
                "EPS1_rms": round(float(row["EPS1_rms"]), 4),
                "PS3_rms": round(float(row["PS3_rms"]), 4),
                "VS1_mean": round(float(row["VS1_mean"]), 4),
            }
        )

    severe_fn = [r for r in error_records if r["true_label"] == 2 and r["predicted_label"] != 2]
    weak_vs_severe = [
        r
        for r in error_records
        if {r["true_label"], r["predicted_label"]} == {1, 2}
    ]
    warmup_errors = [r for r in error_records if r["stable_flag"] == 1]

    by_block: dict[int, int] = {}
    for r in error_records:
        by_block[r["block_id"]] = by_block.get(r["block_id"], 0) + 1

    return {
        "total_errors": len(error_records),
        "error_rate": round(len(error_records) / len(y_true), 4),
        "severe_leakage_false_negatives_count": len(severe_fn),
        "severe_leakage_false_negatives_to_healthy": len(
            [r for r in severe_fn if r["predicted_label"] == 0]
        ),
        "severe_leakage_false_negatives_to_weak": len(
            [r for r in severe_fn if r["predicted_label"] == 1]
        ),
        "weak_vs_severe_confusion_count": len(weak_vs_severe),
        "warmup_misclassifications_count": len(warmup_errors),
        "errors_by_block_id": dict(sorted(by_block.items())),
        "error_rows": error_records,
    }


def _plot_confusion_matrices(
    selected_name: str,
    model_version: str,
    slice_results: dict[str, dict[str, Any]],
    output_path: Path,
) -> None:
    """Save a 3-panel confusion matrix figure (Overall, Steady-State, Warm-Up)."""
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))
    panels = [
        ("overall", f"Overall Test (n={slice_results['overall']['n_samples']})"),
        ("stable_0", f"Steady-State stable_flag=0 (n={slice_results['stable_0']['n_samples']})"),
        ("unstable_1", f"Warm-Up stable_flag=1 (n={slice_results['unstable_1']['n_samples']})"),
    ]
    short_labels = ["No Leak (0)", "Weak (1)", "Severe (2)"]

    for ax, (key, title) in zip(axes, panels):
        cm = np.array(slice_results[key]["confusion_matrix"])
        sns.heatmap(
            cm,
            annot=True,
            fmt="d",
            cmap="Blues",
            cbar=False,
            xticklabels=short_labels,
            yticklabels=short_labels,
            ax=ax,
        )
        ax.set_title(title, fontsize=11)
        ax.set_xlabel("Predicted Label")
        ax.set_ylabel("True Label")

    fig.suptitle(
        f"AEGIS Held-Out Test Confusion Matrices — {selected_name} ({model_version})",
        fontsize=13,
        y=1.02,
    )
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()


def evaluate_models(
    processed_dir: Path,
    models_dir: Path,
    reports_dir: Path,
    model_version: str | None = None,
) -> dict[str, Any]:
    """Run full independent audit of trained models on the untouched test set."""
    registry = json.loads((models_dir / "model_registry.json").read_text(encoding="utf-8"))
    version = model_version or registry["active_version"]
    version_dir = models_dir / version
    train_meta = json.loads((version_dir / "training_metadata.json").read_text(encoding="utf-8"))
    selected_model = train_meta["recommended_model"]

    train_df = pd.read_csv(processed_dir / "train.csv")
    test_df = pd.read_csv(processed_dir / "test.csv")

    split_audit = verify_leakage_free_split(train_df, test_df)
    verify_engineered_features(test_df, check_finite=True)

    X_train, y_train, _ = extract_model_inputs(train_df, PRIMARY_TARGET)
    X_test, y_test, meta_test = extract_model_inputs(test_df, PRIMARY_TARGET)

    # Audit feature list for any target/identifier/stable_flag leakage
    selected_features = train_meta["selected_features"]
    leaked_features = sorted(FORBIDDEN_FEATURE_COLUMNS.intersection(selected_features))
    assert not leaked_features, f"Forbidden features detected in model inputs: {leaked_features}"

    stable_arr = meta_test["stable_flag"].to_numpy()
    masks = {
        "overall": np.ones(len(test_df), dtype=bool),
        "stable_0": stable_arr == 0,
        "unstable_1": stable_arr == 1,
    }

    y_train_np = y_train.to_numpy()
    y_test_np = y_test.to_numpy()

    all_models_audit: dict[str, Any] = {}
    classification_reports_out: dict[str, Any] = {}

    for model_name in ("logistic_regression", "random_forest", "hist_gradient_boosting"):
        pipe = joblib.load(version_dir / f"{model_name}.joblib")

        # Train resubstitution score (strictly for overfitting gap measurement)
        train_pred = pipe.predict(X_train)
        train_metrics = _slice_metrics(y_train_np, train_pred)

        test_pred = pipe.predict(X_test)
        test_proba = pipe.predict_proba(X_test)

        slices: dict[str, Any] = {}
        cls_reports_model: dict[str, Any] = {}
        for slice_name, mask in masks.items():
            res = _slice_metrics(y_test_np[mask], test_pred[mask])
            cls_reports_model[slice_name] = res.pop("classification_report")
            slices[slice_name] = res

        cv_oof = train_meta["models"][model_name]["cv"]["oof_overall"]
        error_analysis = _collect_error_analysis(test_df, y_test_np, test_pred, test_proba)

        all_models_audit[model_name] = {
            "is_selected": model_name == selected_model,
            "overfitting_check": {
                "train_resubstitution_accuracy": train_metrics["accuracy"],
                "train_resubstitution_macro_f1": train_metrics["macro_f1_3class"],
                "cv_5fold_accuracy": cv_oof["accuracy"],
                "cv_5fold_macro_f1": cv_oof["macro_f1"],
                "test_accuracy": slices["overall"]["accuracy"],
                "test_macro_f1": slices["overall"]["macro_f1_3class"],
                "train_minus_cv_f1_gap": round(
                    train_metrics["macro_f1_3class"] - cv_oof["macro_f1"], 4
                ),
                "cv_minus_test_f1_gap": round(
                    cv_oof["macro_f1"] - slices["overall"]["macro_f1_3class"], 4
                ),
            },
            "slices": slices,
            "error_analysis": error_analysis,
        }
        classification_reports_out[model_name] = cls_reports_model

    reports_dir.mkdir(parents=True, exist_ok=True)

    # Save confusion matrix figure for the selected model
    cm_path = reports_dir / "confusion_matrix.png"
    _plot_confusion_matrices(
        selected_name=selected_model,
        model_version=version,
        slice_results=all_models_audit[selected_model]["slices"],
        output_path=cm_path,
    )

    metrics_payload = {
        "model_version": version,
        "selected_model": selected_model,
        "leakage_audit": {
            **split_audit,
            "forbidden_features_in_model": leaked_features,
            "stable_flag_excluded_from_features": "stable_flag" not in selected_features,
            "selected_feature_count": len(selected_features),
        },
        "test_slice_sizes": {k: int(v.sum()) for k, v in masks.items()},
        "selected_model_metrics": all_models_audit[selected_model],
        "all_models": all_models_audit,
    }

    with (reports_dir / "metrics.json").open("w", encoding="utf-8") as handle:
        json.dump(metrics_payload, handle, indent=2)

    with (reports_dir / "classification_report.json").open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "model_version": version,
                "selected_model": selected_model,
                "selected_model_reports": classification_reports_out[selected_model],
                "all_models_reports": classification_reports_out,
            },
            handle,
            indent=2,
        )

    return metrics_payload


def main() -> None:
    ml_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Independent test-set evaluation for AEGIS.")
    parser.add_argument("--processed-dir", type=Path, default=ml_dir / "data" / "processed")
    parser.add_argument("--models-dir", type=Path, default=ml_dir / "models")
    parser.add_argument("--reports-dir", type=Path, default=ml_dir / "reports")
    parser.add_argument("--model-version", default=None)
    args = parser.parse_args()

    payload = evaluate_models(
        processed_dir=args.processed_dir,
        models_dir=args.models_dir,
        reports_dir=args.reports_dir,
        model_version=args.model_version,
    )
    print(json.dumps(payload["selected_model_metrics"], indent=2))


if __name__ == "__main__":
    main()
