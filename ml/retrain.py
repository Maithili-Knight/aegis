"""Controlled retraining, operating-condition-grouped evaluation, and registry governance
for AEGIS internal_pump_leakage classification using verified maintenance outcomes.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupShuffleSplit, StratifiedGroupKFold
from sklearn.pipeline import Pipeline

from ml.preprocessing_pipeline import (
    ENGINEERED_FEATURES,
    PRIMARY_TARGET,
    build_tree_preprocessing_pipeline,
    extract_model_inputs,
    sanitize_infinite_values,
)
from ml.train import CLASS_LABELS, _sha256_file, compute_classification_metrics, evaluate_group_cv

FEATURE_VERSION = "features-v1.0-55sel"


def _compute_dataset_version(
    uci_train_count: int,
    candidates: list[dict[str, Any]],
) -> str:
    canonical = [
        {
            "outcome_id": item.get("outcome_id"),
            "work_order_id": item.get("work_order_id"),
            "asset_id": item.get("asset_id"),
            "label": int(item["verified_leakage_class"]),
            "group": str(item.get("operating_group", "")),
        }
        for item in sorted(candidates, key=lambda c: (int(c.get("work_order_id", 0)), int(c.get("outcome_id", 0))))
    ]
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode("utf-8")).hexdigest()[:10]
    return f"ds-uci{uci_train_count}-wo{len(candidates)}-{digest}"


def _format_per_class(metrics: dict[str, Any]) -> dict[str, dict[str, Any]]:
    support = metrics.get("support", [0, 0, 0])
    return {
        str(cls): {
            "precision": metrics.get(f"precision_class_{cls}", 0.0),
            "recall": metrics.get(f"recall_class_{cls}", 0.0),
            "f1": metrics.get(f"f1_class_{cls}", 0.0),
            "support": int(support[idx]) if idx < len(support) else 0,
        }
        for idx, cls in enumerate(CLASS_LABELS)
    }


def _candidates_to_dataframe(candidates: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for idx, item in enumerate(candidates):
        snap = item.get("feature_snapshot") or {}
        row: dict[str, Any] = {}
        for col in ENGINEERED_FEATURES:
            val = snap.get(col, np.nan)
            row[col] = np.nan if val is None else float(val)
        row["cycle_id"] = -(idx + 1)
        row["block_id"] = f"wo_{item['operating_group']}"
        row["cooler_condition"] = np.nan
        row["valve_condition"] = np.nan
        row[PRIMARY_TARGET] = int(item["verified_leakage_class"])
        row["hydraulic_accumulator"] = np.nan
        row["stable_flag"] = 0
        rows.append(row)
    return sanitize_infinite_values(pd.DataFrame(rows))


def _split_candidates_by_group(
    cand_df: pd.DataFrame,
    random_state: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split verified maintenance outcome episodes by operating_group without leakage."""
    unique_groups = cand_df["block_id"].unique().tolist()
    if len(unique_groups) < 2:
        raise ValueError(
            "At least 2 distinct operating/maintenance groups are required to hold out a non-overlapping test slice."
        )

    y = cand_df[PRIMARY_TARGET].astype(int)
    groups = cand_df["block_id"]

    # Bound n_splits by minimum class group count so small pools split without ValueError
    groups_per_class = cand_df.groupby(PRIMARY_TARGET)["block_id"].nunique()
    min_class_groups = int(groups_per_class.min())
    n_splits = min(4, len(unique_groups), min_class_groups)

    if n_splits >= 2:
        splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
        train_idx, test_idx = next(splitter.split(cand_df, y, groups))
    else:
        gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=random_state)
        train_idx, test_idx = next(gss.split(cand_df, y, groups))

    return cand_df.iloc[train_idx].copy(), cand_df.iloc[test_idx].copy()


def _build_hgb_pipeline(random_state: int = 42) -> Pipeline:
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


def _load_active_pipeline(models_dir: Path, version: str) -> Pipeline:
    version_dir = models_dir / version
    meta_path = version_dir / "training_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    model_name = meta.get("recommended_model", "hist_gradient_boosting")
    return joblib.load(version_dir / f"{model_name}.joblib")


def update_model_registry(
    models_dir: Path,
    version: str,
    version_entry: dict[str, Any],
    set_active: bool = False,
) -> dict[str, Any]:
    """Update model_registry.json safely without deleting historical versions."""
    reg_path = models_dir / "model_registry.json"
    if reg_path.exists():
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
    else:
        registry = {"active_version": version, "versions": {}}

    versions = registry.setdefault("versions", {})
    versions[version] = {**versions.get(version, {}), **version_entry}
    if set_active:
        registry["active_version"] = version
    reg_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return registry


def set_active_registry_version(models_dir: Path, version: str) -> dict[str, Any]:
    """Point model_registry.json active_version to an existing verified artifact directory."""
    reg_path = models_dir / "model_registry.json"
    registry = json.loads(reg_path.read_text(encoding="utf-8"))
    version_dir = models_dir / version
    if not version_dir.exists() or not (version_dir / "training_metadata.json").exists():
        raise FileNotFoundError(f"Model version artifacts not found for '{version}'.")
    registry["active_version"] = version
    reg_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    return registry


def execute_controlled_retraining(
    processed_dir: Path,
    models_dir: Path,
    verified_candidates: list[dict[str, Any]],
    base_version: str,
    candidate_version: str,
    min_new_samples: int = 6,
    min_distinct_classes: int = 2,
    random_state: int = 42,
    n_cv_splits: int = 5,
) -> dict[str, Any]:
    """Validate candidate outcome readiness and run controlled HistGradientBoosting retraining.

    Never promotes the candidate model automatically. Returns status, dataset/feature metadata,
    comparison metrics against the active baseline, validation gates, and saved artifact path.
    """
    train_df = pd.read_csv(processed_dir / "train.csv")
    test_df = pd.read_csv(processed_dir / "test.csv")

    train_df = train_df.copy()
    test_df = test_df.copy()
    train_df["block_id"] = "uci_" + train_df["block_id"].astype(str)
    test_df["block_id"] = "uci_test_" + test_df["block_id"].astype(str)

    n_candidates = len(verified_candidates)
    cand_classes = sorted({int(c["verified_leakage_class"]) for c in verified_candidates})
    cand_groups = sorted({str(c["operating_group"]) for c in verified_candidates})
    simulated_candidates = sum(1 for c in verified_candidates if bool(c.get("contains_simulated")))
    class_counts = {
        str(cls): sum(1 for c in verified_candidates if int(c["verified_leakage_class"]) == cls)
        for cls in CLASS_LABELS
    }

    dataset_version = _compute_dataset_version(len(train_df), verified_candidates)
    split_strategy = f"StratifiedGroupKFold(n_splits={n_cv_splits}, group=operating_condition_episode)"

    candidate_summary = {
        "eligible_verified_outcomes": n_candidates,
        "min_required_outcomes": min_new_samples,
        "distinct_classes_present": cand_classes,
        "min_required_classes": min_distinct_classes,
        "distinct_operating_groups": len(cand_groups),
        "class_distribution": class_counts,
        "contains_simulated_outcomes": simulated_candidates > 0,
        "simulated_outcome_count": simulated_candidates,
        "uci_base_train_rows": int(len(train_df)),
        "uci_heldout_test_rows": int(len(test_df)),
    }

    gates: list[dict[str, Any]] = [
        {
            "gate": "sufficient_new_samples",
            "passed": n_candidates >= min_new_samples,
            "actual": n_candidates,
            "required": f">= {min_new_samples}",
            "detail": (
                f"Found {n_candidates} verified eligible maintenance outcome(s); "
                f"require at least {min_new_samples}."
            ),
        },
        {
            "gate": "class_diversity",
            "passed": len(cand_classes) >= min_distinct_classes,
            "actual": len(cand_classes),
            "required": f">= {min_distinct_classes} classes",
            "detail": f"Verified classes present: {cand_classes}.",
        },
        {
            "gate": "operating_group_count",
            "passed": len(cand_groups) >= 2,
            "actual": len(cand_groups),
            "required": ">= 2 independent episodes",
            "detail": f"Found {len(cand_groups)} independent operating-condition episode(s).",
        },
    ]

    if not all(g["passed"] for g in gates):
        return {
            "status": "INSUFFICIENT_DATA",
            "validation_passed": False,
            "base_model_version": base_version,
            "candidate_model_version": None,
            "dataset_version": dataset_version,
            "feature_version": FEATURE_VERSION,
            "split_strategy": split_strategy,
            "candidate_summary": candidate_summary,
            "validation_gates": gates,
            "metrics": None,
            "comparison_summary": None,
            "artifact_dir": None,
            "message": (
                "Retraining unavailable / not recommended: insufficient verified maintenance "
                "outcomes matching label-quality and diversity requirements."
            ),
        }

    cand_df = _candidates_to_dataframe(verified_candidates)
    cand_train_df, cand_test_df = _split_candidates_by_group(cand_df, random_state=random_state)

    combined_train_df = pd.concat([train_df, cand_train_df], ignore_index=True)
    combined_bench_df = pd.concat([test_df, cand_test_df], ignore_index=True)

    train_groups_set = set(combined_train_df["block_id"].astype(str))
    bench_groups_set = set(combined_bench_df["block_id"].astype(str))
    overlapping_groups = len(train_groups_set.intersection(bench_groups_set))

    X_train, y_train, meta_train = extract_model_inputs(combined_train_df, PRIMARY_TARGET)
    X_uci_test, y_uci_test, _ = extract_model_inputs(test_df, PRIMARY_TARGET)
    X_cand_test, y_cand_test, _ = extract_model_inputs(cand_test_df, PRIMARY_TARGET)
    X_bench, y_bench, _ = extract_model_inputs(combined_bench_df, PRIMARY_TARGET)

    # Evaluate active baseline on exact same benchmarks
    base_pipe = _load_active_pipeline(models_dir, base_version)
    base_uci_metrics = compute_classification_metrics(
        y_uci_test.to_numpy(), base_pipe.predict(X_uci_test)
    )
    base_cand_metrics = compute_classification_metrics(
        y_cand_test.to_numpy(), base_pipe.predict(X_cand_test)
    )
    base_bench_metrics = compute_classification_metrics(
        y_bench.to_numpy(), base_pipe.predict(X_bench)
    )

    # Run operating-group-aware CV strictly on training data
    cv_res = evaluate_group_cv(
        builder=lambda: _build_hgb_pipeline(random_state=random_state),
        X_train=X_train,
        y_train=y_train,
        groups=meta_train["block_id"],
        stable_flag=meta_train["stable_flag"],
        n_splits=n_cv_splits,
        random_state=random_state,
    )

    candidate_pipe = _build_hgb_pipeline(random_state=random_state)
    candidate_pipe.fit(X_train, y_train)

    cand_uci_metrics = compute_classification_metrics(
        y_uci_test.to_numpy(), candidate_pipe.predict(X_uci_test)
    )
    cand_cand_metrics = compute_classification_metrics(
        y_cand_test.to_numpy(), candidate_pipe.predict(X_cand_test)
    )
    cand_bench_metrics = compute_classification_metrics(
        y_bench.to_numpy(), candidate_pipe.predict(X_bench)
    )

    gates.extend(
        [
            {
                "gate": "zero_group_leakage",
                "passed": overlapping_groups == 0,
                "actual": overlapping_groups,
                "required": "== 0 overlapping groups",
                "detail": f"Overlapping operating groups between train and held-out benchmark: {overlapping_groups}.",
            },
            {
                "gate": "cv_macro_f1_quality",
                "passed": cv_res["oof_overall"]["macro_f1"] >= 0.95,
                "actual": cv_res["oof_overall"]["macro_f1"],
                "required": ">= 0.95",
                "detail": f"5-fold Group-CV OOF Macro F1 = {cv_res['oof_overall']['macro_f1']}.",
            },
            {
                "gate": "uci_macro_f1_non_regression",
                "passed": (
                    cand_uci_metrics["macro_f1"] >= 0.94
                    and cand_uci_metrics["macro_f1"] >= base_uci_metrics["macro_f1"] - 0.005
                ),
                "actual": cand_uci_metrics["macro_f1"],
                "required": f">= {round(max(0.94, base_uci_metrics['macro_f1'] - 0.005), 4)}",
                "detail": (
                    f"UCI held-out Macro F1: candidate {cand_uci_metrics['macro_f1']} vs "
                    f"active ({base_version}) {base_uci_metrics['macro_f1']}."
                ),
            },
            {
                "gate": "severe_leakage_recall_safety",
                "passed": (
                    cand_uci_metrics["severe_leakage_recall"] >= 0.90
                    and cand_uci_metrics["severe_leakage_recall"]
                    >= base_uci_metrics["severe_leakage_recall"] - 0.02
                ),
                "actual": cand_uci_metrics["severe_leakage_recall"],
                "required": f">= {round(max(0.90, base_uci_metrics['severe_leakage_recall'] - 0.02), 4)}",
                "detail": (
                    f"Severe leakage recall (UCI held-out): candidate "
                    f"{cand_uci_metrics['severe_leakage_recall']} vs active {base_uci_metrics['severe_leakage_recall']}."
                ),
            },
        ]
    )

    validation_passed = all(g["passed"] for g in gates)

    # Save candidate artifacts into versioned folder (never overwrite v1.0.0 or auto-promote)
    version_dir = models_dir / candidate_version
    version_dir.mkdir(parents=True, exist_ok=True)
    model_path = version_dir / "hist_gradient_boosting.joblib"
    joblib.dump(candidate_pipe, model_path)
    joblib.dump(candidate_pipe.named_steps["preprocessor"], version_dir / "preprocessing_tree.joblib")

    # Preserve compatible anomaly detector artifact alongside candidate version
    base_anomaly = models_dir / base_version / "isolation_forest_anomaly.joblib"
    if base_anomaly.exists():
        shutil.copy2(base_anomaly, version_dir / "isolation_forest_anomaly.joblib")

    base_meta = json.loads((models_dir / base_version / "training_metadata.json").read_text(encoding="utf-8"))
    selected_features = list(candidate_pipe.named_steps["preprocessor"].get_feature_names_out())

    metrics_payload = {
        "candidate": {
            "cv_oof": cv_res["oof_overall"],
            "uci_heldout": cand_uci_metrics,
            "verified_outcomes_heldout": cand_cand_metrics,
            "overall_heldout": cand_bench_metrics,
            "per_class": _format_per_class(cand_bench_metrics),
        },
        "baseline": {
            "version": base_version,
            "uci_heldout": base_uci_metrics,
            "verified_outcomes_heldout": base_cand_metrics,
            "overall_heldout": base_bench_metrics,
            "per_class": _format_per_class(base_bench_metrics),
        },
    }

    comparison_summary = {
        "base_version": base_version,
        "candidate_version": candidate_version,
        "accuracy_delta_uci": round(cand_uci_metrics["accuracy"] - base_uci_metrics["accuracy"], 4),
        "macro_f1_delta_uci": round(cand_uci_metrics["macro_f1"] - base_uci_metrics["macro_f1"], 4),
        "severe_recall_delta_uci": round(
            cand_uci_metrics["severe_leakage_recall"] - base_uci_metrics["severe_leakage_recall"], 4
        ),
        "accuracy_delta_overall": round(
            cand_bench_metrics["accuracy"] - base_bench_metrics["accuracy"], 4
        ),
        "macro_f1_delta_overall": round(
            cand_bench_metrics["macro_f1"] - base_bench_metrics["macro_f1"], 4
        ),
        "candidate_train_rows": int(len(cand_train_df)),
        "candidate_heldout_rows": int(len(cand_test_df)),
    }

    metadata_out = {
        "model_version": candidate_version,
        "parent_version": base_version,
        "trained_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "random_state": random_state,
        "target": PRIMARY_TARGET,
        "dataset_version": dataset_version,
        "feature_version": FEATURE_VERSION,
        "cv_strategy": split_strategy,
        "split_audit": {
            "base_train_rows": int(len(train_df)),
            "candidate_train_rows": int(len(cand_train_df)),
            "uci_test_rows": int(len(test_df)),
            "candidate_test_rows": int(len(cand_test_df)),
            "overlapping_groups": overlapping_groups,
        },
        "selected_features": selected_features,
        "selected_feature_count": len(selected_features),
        "recommended_model": "hist_gradient_boosting",
        "models": {
            "hist_gradient_boosting": {
                "artifact_path": f"models/{candidate_version}/hist_gradient_boosting.joblib",
                "artifact_sha256": _sha256_file(model_path),
                "cv": cv_res,
                "test_overall": cand_bench_metrics,
                "uci_test": cand_uci_metrics,
            }
        },
        "base_selected_features_reference": base_meta.get("selected_features", []),
    }
    meta_path = version_dir / "training_metadata.json"
    meta_path.write_text(json.dumps(metadata_out, indent=2), encoding="utf-8")

    update_model_registry(
        models_dir=models_dir,
        version=candidate_version,
        version_entry={
            "trained_at_utc": metadata_out["trained_at_utc"],
            "recommended_model": "hist_gradient_boosting",
            "recommended_artifact": f"models/{candidate_version}/hist_gradient_boosting.joblib",
            "cv_oof_macro_f1": cv_res["oof_overall"]["macro_f1"],
            "cv_oof_severe_recall": cv_res["oof_overall"]["severe_leakage_recall"],
            "dataset_version": dataset_version,
            "feature_version": FEATURE_VERSION,
            "metadata_path": f"models/{candidate_version}/training_metadata.json",
            "status": "AWAITING_APPROVAL" if validation_passed else "FAILED_VALIDATION",
        },
        set_active=False,
    )

    return {
        "status": "AWAITING_APPROVAL" if validation_passed else "FAILED_VALIDATION",
        "validation_passed": validation_passed,
        "base_model_version": base_version,
        "candidate_model_version": candidate_version,
        "dataset_version": dataset_version,
        "feature_version": FEATURE_VERSION,
        "split_strategy": split_strategy,
        "candidate_summary": candidate_summary,
        "validation_gates": gates,
        "metrics": metrics_payload,
        "comparison_summary": comparison_summary,
        "artifact_dir": str(version_dir),
        "message": (
            f"Candidate {candidate_version} passed validation gates and is awaiting ADMIN approval."
            if validation_passed
            else f"Candidate {candidate_version} failed one or more promotion gates and cannot be deployed."
        ),
    }
