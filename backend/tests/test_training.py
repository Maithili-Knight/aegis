import json
from pathlib import Path

import joblib
import pandas as pd

from ml.preprocessing_pipeline import extract_model_inputs

MODELS_DIR = Path(__file__).resolve().parents[2] / "ml" / "models"
PROCESSED_DIR = Path(__file__).resolve().parents[2] / "ml" / "data" / "processed"
REPORTS_DIR = Path(__file__).resolve().parents[2] / "ml" / "reports"


def test_saved_model_registry_and_inference_artifacts():
    registry_path = MODELS_DIR / "model_registry.json"
    assert registry_path.exists()
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    version = registry["active_version"]
    assert version == "v1.0.0"

    version_dir = MODELS_DIR / version
    for fname in (
        "preprocessing_tree.joblib",
        "preprocessing_linear.joblib",
        "logistic_regression.joblib",
        "random_forest.joblib",
        "hist_gradient_boosting.joblib",
        "training_metadata.json",
    ):
        assert (version_dir / fname).exists(), f"Missing artifact {fname}"

    comp = pd.read_csv(REPORTS_DIR / "model_comparison.csv")
    assert len(comp) == 12
    assert set(comp["model"]) == {
        "logistic_regression",
        "random_forest",
        "hist_gradient_boosting",
    }

    # Verify saved model pipelines predict cleanly on raw 119-feature test sample
    test_df = pd.read_csv(PROCESSED_DIR / "test.csv").head(5)
    X_sample, _, _ = extract_model_inputs(test_df)
    for model_name in ("logistic_regression", "random_forest", "hist_gradient_boosting"):
        pipe = joblib.load(version_dir / f"{model_name}.joblib")
        preds = pipe.predict(X_sample)
        probs = pipe.predict_proba(X_sample)
        assert len(preds) == 5
        assert set(preds).issubset({0, 1, 2})
        assert probs.shape == (5, 3)
