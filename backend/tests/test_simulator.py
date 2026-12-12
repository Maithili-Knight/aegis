from datetime import datetime, timedelta, timezone

import numpy as np

from simulator.config import SimulatorConfig
from simulator.sensor_simulator import (
    AegisSensorSimulator,
    build_asset_offsets,
    generate_cycle_readings,
)


def test_simulator_assets_produce_distinct_but_reproducible_readings():
    now = datetime(2026, 12, 12, 5, 0, 0, tzinfo=timezone.utc)
    r1_a, _ = generate_cycle_readings(
        asset_id=1,
        mode="NORMAL",
        cycle_index=0,
        total_cycles=5,
        rng=np.random.default_rng(42),
        asset_offsets=build_asset_offsets(1, 42),
        now_utc=now,
    )
    r1_b, _ = generate_cycle_readings(
        asset_id=1,
        mode="NORMAL",
        cycle_index=0,
        total_cycles=5,
        rng=np.random.default_rng(42),
        asset_offsets=build_asset_offsets(1, 42),
        now_utc=now,
    )
    r2, _ = generate_cycle_readings(
        asset_id=2,
        mode="NORMAL",
        cycle_index=0,
        total_cycles=5,
        rng=np.random.default_rng(42),
        asset_offsets=build_asset_offsets(2, 42),
        now_utc=now,
    )
    assert r1_a == r1_b
    assert r1_a != r2


def test_simulator_missing_and_delayed_and_degrading_modes():
    now = datetime(2026, 12, 12, 5, 0, 0, tzinfo=timezone.utc)
    offsets = build_asset_offsets(1, 7)

    missing_readings, missing_meta = generate_cycle_readings(
        asset_id=1,
        mode="MISSING_DATA",
        cycle_index=0,
        total_cycles=5,
        rng=np.random.default_rng(7),
        asset_offsets=offsets,
        now_utc=now,
    )
    assert len(missing_meta["dropped_sensors"]) > 0
    assert len(missing_readings) < 13

    delayed_readings, delayed_meta = generate_cycle_readings(
        asset_id=1,
        mode="DELAYED_DATA",
        cycle_index=0,
        total_cycles=5,
        rng=np.random.default_rng(7),
        asset_offsets=offsets,
        now_utc=now,
    )
    delayed_dt = datetime.fromisoformat(delayed_meta["timestamp"].replace("Z", "+00:00"))
    assert timedelta(minutes=15) <= (now - delayed_dt) <= timedelta(minutes=45)
    assert all(r["timestamp"] == delayed_meta["timestamp"] for r in delayed_readings)

    _, anom_meta = generate_cycle_readings(
        asset_id=1,
        mode="ANOMALOUS",
        cycle_index=0,
        total_cycles=5,
        rng=np.random.default_rng(7),
        asset_offsets=offsets,
        now_utc=now,
    )
    assert len(anom_meta["anomaly_targets"]) >= 2


def test_simulator_requires_credentials_and_supports_stop_flag():
    cfg = SimulatorConfig(email="admin@aegis.local", password="test-password")
    sim = AegisSensorSimulator(cfg)
    assert sim._stop_requested is False
    sim.request_stop()
    assert sim._stop_requested is True
