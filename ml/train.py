"""Reproducible training, group-aware cross-validation, and model comparison
for AEGIS internal_pump_leakage classification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline

from ml.preprocessing_pipeline import (
    PRIMARY_TARGET,
    build_linear_preprocessing_pipeline,
    build_tree_preprocessing_pipeline,
    extract_model_inputs,
    verify_engineered_features,
    verify_leakage_free_split,
)

CLASS_LABELS = (0, 1, 2)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_classification_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> dict[str, Any]:
    """Compute overall, macro, and per-class metrics including severe leakage recall."""
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true,
        y_pred,
        labels=list(CLASS_LABELS),
        average=None,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(CLASS_LABELS))

    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_precision": round(float(np.mean(precision)), 4),
        "macro_recall": round(float(np.mean(recall)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "precision_class_0": round(float(precision[0]), 4),
        "precision_class_1": round(float(precision[1]), 4),
        "precision_class_2": round(float(precision[2]), 4),
        "recall_class_0": round(float(recall[0]), 4),
        "recall_class_1": round(float(recall[1]), 4),
        "recall_class_2": round(float(recall[2]), 4),
        "severe_leakage_recall": round(float(recall[2]), 4),
        "f1_class_0": round(float(f1[0]), 4),
        "f1_class_1": round(float(f1[1]), 4),
        "f1_class_2": round(float(f1[2]), 4),
        "support": [int(x) for x in support],
        "confusion_matrix": cm.tolist(),
    }


def _model_builders(random_state: int) -> dict[str, Callable[[], Pipeline]]:
    def build_lr() -> Pipeline:
        pre = build_linear_preprocessing_pipeline(drop_ps4=True)
        clf = LogisticRegression(
            class_weight="balanced",
            max_iter=2000,
            random_state=random_state,
        )
        return Pipeline([("preprocessor", pre), ("classifier", clf)])

    def build_rf() -> Pipeline:
        pre = build_tree_preprocessing_pipeline(drop_ps4=True)
        clf = RandomForestClassifier(
            n_estimators=300,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=random_state,
            n_jobs=-1,
        )
        return Pipeline([("preprocessor", pre), ("classifier", clf)])

    def build_hgb() -> Pipeline:
        pre = build_tree_preprocessing_pipeline(drop_ps4=True)
        clf = HistGradientBoostingClassifier(
            max_iter=300,
            learning_rate=0.05,
            max_leaf_nodes=31,
            min_samples_leaf=20,
            class_weight="balanced",
            random_state=random_state,
        )
        return Pipeline([("preprocessor", pre), ("classifier", clf)])

    return {
        "logistic_regression": build_lr,
        "random_forest": build_rf,
        "hist_gradient_boosting": build_hgb,
    }


def evaluate_group_cv(
    builder: Callable[[], Pipeline],
    X_train: pd.DataFrame,
    y_train: pd.Series,
    groups: pd.Series,
    stable_flag: pd.Series,
    n_splits: int = 5,
    random_state: int = 42,
) -> dict[str, Any]:
    """Run leak-free StratifiedGroupKFold cross-validation strictly inside train."""
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
    oof_pred = np.empty(len(X_train), dtype=int)
    fold_metrics: list[dict[str, float]] = []

    for fold_idx, (tr_idx, val_idx) in enumerate(splitter.split(X_train, y_train, groups)):
        X_tr = X_train.iloc[tr_idx]
        y_tr = y_train.iloc[tr_idx]
        X_val = X_train.iloc[val_idx]
        y_val = y_train.iloc[val_idx]

        # Guard against any group overlap inside CV fold
        assert set(groups.iloc[tr_idx]).isdisjoint(set(groups.iloc[val_idx]))

        pipe = builder()
        pipe.fit(X_tr, y_tr)
        preds = pipe.predict(X_val)
        oof_pred[val_idx] = preds

        m = compute_classification_metrics(y_val.to_numpy(), preds)
        fold_metrics.append(
            {
                "fold": fold_idx,
                "n_val": int(len(val_idx)),
                "accuracy": m["accuracy"],
                "macro_f1": m["macro_f1"],
                "severe_leakage_recall": m["severe_leakage_recall"],
            }
        )

    oof_overall = compute_classification_metrics(y_train.to_numpy(), oof_pred)
    steady_mask = (stable_flag.to_numpy() == 0)
    oof_steady = compute_classification_metrics(
        y_train.to_numpy()[steady_mask], oof_pred[steady_mask]
    )

    return {
        "oof_overall": oof_overall,
        "oof_steady": oof_steady,
        "fold_metrics": fold_metrics,
        "cv_macro_f1_mean": round(float(np.mean([f["macro_f1"] for f in fold_metrics])), 4),
        "cv_macro_f1_std": round(float(np.std([f["macro_f1"] for f in fold_metrics])), 4),
        "cv_accuracy_mean": round(float(np.mean([f["accuracy"] for f in fold_metrics])), 4),
        "cv_accuracy_std": round(float(np.std([f["accuracy"] for f in fold_metrics])), 4),
        "cv_severe_recall_mean": round(
            float(np.mean([f["severe_leakage_recall"] for f in fold_metrics])), 4
        ),
        "cv_severe_recall_std": round(
            float(np.std([f["severe_leakage_recall"] for f in fold_metrics])), 4
        ),
    }


def train_and_compare(
    processed_dir: Path,
    models_dir: Path,
    reports_dir: Path,
    model_version: str = "v1.0.0",
    random_state: int = 42,
    n_splits: int = 5,
) -> dict[str, Any]:
    """Train all 3 candidate models, run group CV on train, evaluate once on test, and persist."""
    train_df = pd.read_csv(processed_dir / "train.csv")
    test_df = pd.read_csv(processed_dir / "test.csv")

    split_audit = verify_leakage_free_split(train_df, test_df)
    verify_engineered_features(train_df, check_finite=True)
    verify_engineered_features(test_df, check_finite=True)

    X_train, y_train, meta_train = extract_model_inputs(train_df, PRIMARY_TARGET)
    X_test, y_test, meta_test = extract_model_inputs(test_df, PRIMARY_TARGET)

    version_dir = models_dir / model_version
    version_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    # Save standalone fitted preprocessors (fitted on train only)
    tree_pre = build_tree_preprocessing_pipeline(drop_ps4=True)
    tree_pre.fit(X_train, y_train)
    linear_pre = build_linear_preprocessing_pipeline(drop_ps4=True)
    linear_pre.fit(X_train, y_train)

    tree_pre_path = version_dir / "preprocessing_tree.joblib"
    linear_pre_path = version_dir / "preprocessing_linear.joblib"
    joblib.dump(tree_pre, tree_pre_path)
    joblib.dump(linear_pre, linear_pre_path)

    builders = _model_builders(random_state=random_state)
    results: dict[str, Any] = {}
    comparison_rows: list[dict[str, Any]] = []

    steady_test_mask = (meta_test["stable_flag"].to_numpy() == 0)

    for model_name, builder in builders.items():
        cv_res = evaluate_group_cv(
            builder=builder,
            X_train=X_train,
            y_train=y_train,
            groups=meta_train["block_id"],
            stable_flag=meta_train["stable_flag"],
            n_splits=n_splits,
            random_state=random_state,
        )

        # Fit final model strictly on full training split
        final_pipe = builder()
        final_pipe.fit(X_train, y_train)

        # Evaluate once on held-out test split (never used for selection or tuning)
        test_preds = final_pipe.predict(X_test)
        test_overall = compute_classification_metrics(y_test.to_numpy(), test_preds)
        test_steady = compute_classification_metrics(
            y_test.to_numpy()[steady_test_mask], test_preds[steady_test_mask]
        )

        model_path = version_dir / f"{model_name}.joblib"
        joblib.dump(final_pipe, model_path)

        results[model_name] = {
            "artifact_path": str(model_path.relative_to(models_dir.parent)),
            "artifact_sha256": _sha256_file(model_path),
            "cv": cv_res,
            "test_overall": test_overall,
            "test_steady": test_steady,
        }

        for split_label, metrics in (
            ("group_cv_5fold_oof", cv_res["oof_overall"]),
            ("group_cv_5fold_steady", cv_res["oof_steady"]),
            ("held_out_test", test_overall),
            ("held_out_test_steady", test_steady),
        ):
            comparison_rows.append(
                {
                    "model": model_name,
                    "model_version": model_version,
                    "evaluation_split": split_label,
                    "accuracy": metrics["accuracy"],
                    "macro_precision": metrics["macro_precision"],
                    "macro_recall": metrics["macro_recall"],
                    "macro_f1": metrics["macro_f1"],
                    "precision_class_0": metrics["precision_class_0"],
                    "precision_class_1": metrics["precision_class_1"],
                    "precision_class_2": metrics["precision_class_2"],
                    "recall_class_0": metrics["recall_class_0"],
                    "recall_class_1": metrics["recall_class_1"],
                    "recall_class_2": metrics["recall_class_2"],
                    "severe_leakage_recall": metrics["severe_leakage_recall"],
                    "f1_class_0": metrics["f1_class_0"],
                    "f1_class_1": metrics["f1_class_1"],
                    "f1_class_2": metrics["f1_class_2"],
                }
            )

    comparison_df = pd.DataFrame(comparison_rows)
    comparison_df.to_csv(reports_dir / "model_comparison.csv", index=False)

    # Select strongest model STRICTLY from Group-CV validation performance (never test set!)
    best_model_name = max(
        results.keys(),
        key=lambda name: (
            results[name]["cv"]["oof_overall"]["macro_f1"],
            results[name]["cv"]["oof_overall"]["severe_leakage_recall"],
            results[name]["cv"]["oof_steady"]["macro_f1"],
        ),
    )

    selector = tree_pre.named_steps["selector"]
    trained_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    metadata = {
        "model_version": model_version,
        "trained_at_utc": trained_at,
        "random_state": random_state,
        "target": PRIMARY_TARGET,
        "cv_strategy": f"StratifiedGroupKFold(n_splits={n_splits}, group=block_id)",
        "split_audit": split_audit,
        "selected_features": selector.selected_features_,
        "selected_feature_count": len(selector.selected_features_),
        "selection_criterion": "Highest 5-fold Group-CV OOF macro_f1 (tie-broken by severe_leakage_recall and steady-state CV macro_f1); test set excluded from selection.",
        "recommended_model": best_model_name,
        "preprocessors": {
            "tree": str(tree_pre_path.relative_to(models_dir.parent)),
            "linear": str(linear_pre_path.relative_to(models_dir.parent)),
        },
        "models": results,
    }

    with (version_dir / "training_metadata.json").open("w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)

    registry_path = models_dir / "model_registry.json"
    registry: dict[str, Any] = {"active_version": model_version, "versions": {}}
    if registry_path.exists():
        with registry_path.open("r", encoding="utf-8") as handle:
            existing = json.load(handle)
            if isinstance(existing, dict) and "versions" in existing:
                registry = existing

    registry["active_version"] = model_version
    registry["versions"][model_version] = {
        "trained_at_utc": trained_at,
        "recommended_model": best_model_name,
        "recommended_artifact": results[best_model_name]["artifact_path"],
        "cv_oof_macro_f1": results[best_model_name]["cv"]["oof_overall"]["macro_f1"],
        "cv_oof_severe_recall": results[best_model_name]["cv"]["oof_overall"]["severe_leakage_recall"],
        "metadata_path": str((version_dir / "training_metadata.json").relative_to(models_dir.parent)),
    }

    with registry_path.open("w", encoding="utf-8") as handle:
        json.dump(registry, handle, indent=2)

    return metadata


def main() -> None:
    ml_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Train and compare AEGIS pump leakage classification models."
    )
    parser.add_argument("--processed-dir", type=Path, default=ml_dir / "data" / "processed")
    parser.add_argument("--models-dir", type=Path, default=ml_dir / "models")
    parser.add_argument("--reports-dir", type=Path, default=ml_dir / "reports")
    parser.add_argument("--model-version", default="v1.0.0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--folds", type=int, default=5)
    args = parser.parse_args()

    metadata = train_and_compare(
        processed_dir=args.processed_dir,
        models_dir=args.models_dir,
        reports_dir=args.reports_dir,
        model_version=args.model_version,
        random_state=args.seed,
        n_splits=args.folds,
    )

    summary = {
        "model_version": metadata["model_version"],
        "recommended_model": metadata["recommended_model"],
        "models": {
            name: {
                "cv_oof": info["cv"]["oof_overall"],
                "cv_steady": info["cv"]["oof_steady"],
                "cv_fold_macro_f1": f"{info['cv']['cv_macro_f1_mean']} +/- {info['cv']['cv_macro_f1_std']}",
                "test_overall": info["test_overall"],
                "test_steady": info["test_steady"],
            }
            for name, info in metadata["models"].items()
        },
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
