from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from ml.anomaly import detect_anomaly

PROCESSED_DIR = Path(__file__).resolve().parents[2] / "ml" / "data" / "processed"


def _sample_normal_dict() -> dict:
    test_df = pd.read_csv(PROCESSED_DIR / "test.csv")
    row = test_df[(test_df["internal_pump_leakage"] == 0) & (test_df["stable_flag"] == 0)].iloc[0]
    return row.to_dict()


def test_detect_anomaly_normal_and_abnormal_readings():
    now = datetime(2026, 12, 12, 6, 0, 0, tzinfo=timezone.utc)
    normal_row = _sample_normal_dict()

    normal_res = detect_anomaly(normal_row, timestamp=now, reference_time=now)
    assert normal_res["validation_passed"] is True
    assert normal_res["is_anomaly"] is False
    assert normal_res["anomaly_type"] == "NORMAL"
    assert 0.0 <= normal_res["anomaly_score"] < 0.5
    assert normal_res["affected_sensors"] == []

    # Severe abnormal physical shift (low efficiency + low flow + high vibration + high power)
    abnormal_row = dict(normal_row)
    abnormal_row["SE_rms"] = 22.0
    abnormal_row["FS1_mean"] = 1.8
    abnormal_row["VS1_max"] = 2.4
    abnormal_row["EPS1_max"] = 2980.0

    anom_res = detect_anomaly(abnormal_row, timestamp=now, reference_time=now)
    assert anom_res["validation_passed"] is True
    assert anom_res["is_anomaly"] is True
    assert anom_res["anomaly_type"] == "ML_BEHAVIORAL_ANOMALY"
    assert anom_res["anomaly_score"] > 0.5
    assert len(anom_res["affected_sensors"]) >= 1
    assert "not automatically a confirmed equipment failure" in anom_res["explanation"].lower()


def test_detect_anomaly_missing_and_stale_and_invalid_and_insufficient_history():
    now = datetime(2026, 12, 12, 6, 0, 0, tzinfo=timezone.utc)
    base = _sample_normal_dict()

    # 1. Missing sensor values
    missing = dict(base)
    missing["SE_rms"] = np.nan
    missing.pop("FS1_mean", None)
    res_missing = detect_anomaly(missing, timestamp=now, reference_time=now)
    assert res_missing["validation_passed"] is False
    assert res_missing["is_anomaly"] is True
    assert res_missing["anomaly_type"] == "MISSING_DATA"
    assert set(res_missing["affected_sensors"]) == {"FS1", "SE"}

    # 2. Stale / delayed readings
    stale_ts = (now - timedelta(minutes=20)).isoformat().replace("+00:00", "Z")
    res_stale = detect_anomaly(base, timestamp=stale_ts, reference_time=now, max_staleness_seconds=300.0)
    assert res_stale["validation_passed"] is False
    assert res_stale["is_anomaly"] is True
    assert res_stale["anomaly_type"] == "STALE_DATA"

    # 3. Invalid physical sensor range
    invalid = dict(base)
    invalid["PS1_max"] = -15.0
    invalid["SE_rms"] = 150.0
    res_invalid = detect_anomaly(invalid, timestamp=now, reference_time=now)
    assert res_invalid["validation_passed"] is False
    assert res_invalid["is_anomaly"] is True
    assert res_invalid["anomaly_type"] == "INVALID_PHYSICAL_RANGE"
    assert set(res_invalid["affected_sensors"]) == {"PS1", "SE"}

    # 4. Non-numeric / infinite values
    inf_case = dict(base)
    inf_case["EPS1_rms"] = float("inf")
    res_inf = detect_anomaly(inf_case, timestamp=now, reference_time=now)
    assert res_inf["validation_passed"] is False
    assert res_inf["anomaly_type"] == "INVALID_PHYSICAL_RANGE"

    # 5. Insufficient sensor history
    res_hist = detect_anomaly(base, timestamp=now, reference_time=now, history_count=1, min_history_cycles=3)
    assert res_hist["validation_passed"] is False
    assert res_hist["is_anomaly"] is True
    assert res_hist["anomaly_type"] == "INSUFFICIENT_HISTORY"
