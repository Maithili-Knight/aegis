import json
from pathlib import Path

REPORTS_DIR = Path(__file__).resolve().parents[2] / "ml" / "reports"


def test_evaluation_outputs_and_leakage_audit():
    metrics_path = REPORTS_DIR / "metrics.json"
    cls_report_path = REPORTS_DIR / "classification_report.json"
    cm_fig_path = REPORTS_DIR / "confusion_matrix.png"
    eval_md_path = REPORTS_DIR / "evaluation_report.md"

    for path in (metrics_path, cls_report_path, cm_fig_path, eval_md_path):
        assert path.exists(), f"Missing evaluation artifact: {path}"
        assert path.stat().st_size > 0

    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert metrics["leakage_audit"]["overlapping_blocks"] == 0
    assert metrics["leakage_audit"]["overlapping_cycles"] == 0
    assert metrics["leakage_audit"]["forbidden_features_in_model"] == []
    assert metrics["leakage_audit"]["stable_flag_excluded_from_features"] is True

    selected = metrics["selected_model_metrics"]
    for slice_key in ("overall", "stable_0", "unstable_1"):
        assert slice_key in selected["slices"]
        assert "confusion_matrix" in selected["slices"][slice_key]

    cls_rep = json.loads(cls_report_path.read_text(encoding="utf-8"))
    assert cls_rep["selected_model"] == metrics["selected_model"]
    assert set(cls_rep["selected_model_reports"].keys()) == {
        "overall",
        "stable_0",
        "unstable_1",
    }
