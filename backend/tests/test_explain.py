from pathlib import Path

import pandas as pd
import pytest

from ml.explain import explain_prediction

PROCESSED_DIR = Path(__file__).resolve().parents[2] / "ml" / "data" / "processed"
REPORTS_DIR = Path(__file__).resolve().parents[2] / "ml" / "reports"


def test_shap_report_artifacts_exist():
    for path in (
        REPORTS_DIR / "shap_summary.png",
        REPORTS_DIR / "feature_importance.csv",
        REPORTS_DIR / "shap_report.md",
        REPORTS_DIR / "figures" / "shap_waterfall_class_0.png",
        REPORTS_DIR / "figures" / "shap_waterfall_class_1.png",
        REPORTS_DIR / "figures" / "shap_waterfall_class_2.png",
    ):
        assert path.exists(), f"Missing SHAP artifact: {path}"
        assert path.stat().st_size > 0

    imp = pd.read_csv(REPORTS_DIR / "feature_importance.csv")
    assert len(imp) == 55
    assert imp["mean_abs_shap_overall"].is_monotonic_decreasing


def test_explain_prediction_across_all_three_classes():
    test_df = pd.read_csv(PROCESSED_DIR / "test.csv")
    # Representative steady-state test cycles for classes 0, 1, 2
    for expected_cls, cycle_id in ((0, 303), (1, 395), (2, 211)):
        row = test_df[test_df["cycle_id"] == cycle_id].iloc[0]
        result = explain_prediction(row, top_k=6)

        assert result["predicted_class"] == expected_cls
        assert len(result["top_features"]) == 6
        assert any(f["direction"] == "positive" for f in result["top_features"])
        for feat in result["top_features"]:
            assert "feature" in feat
            assert "value" in feat
            assert "shap_contribution" in feat
            assert feat["direction"] in ("positive", "negative")
        assert isinstance(result["explanation"], str) and len(result["explanation"]) > 20
        assert "causality" in result["explanation"].lower()


def test_explain_prediction_accepts_partial_dict_and_imputes_safely():
    test_df = pd.read_csv(PROCESSED_DIR / "test.csv")
    row_dict = test_df.iloc[0].to_dict()
    # Remove one feature to verify median imputation path inside explain_prediction
    row_dict.pop("EPS1_max", None)

    result = explain_prediction(row_dict, top_k=5)
    assert result["predicted_class"] in (0, 1, 2)
    assert len(result["top_features"]) == 5
    with pytest.raises(ValueError, match="target_class"):
        explain_prediction(row_dict, target_class=99)
