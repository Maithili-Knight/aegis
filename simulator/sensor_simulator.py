"""Industrial hydraulic pump sensor simulator for AEGIS.

Generates configurable multi-asset telemetry streams supporting NORMAL, DEGRADING,
ANOMALOUS, MISSING_DATA, and DELAYED_DATA operating modes, plus optional edge-case
probes for invalid values and duplicate-submission idempotency.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import numpy as np
import requests

from simulator.config import (
    UCI_PUMP_SENSOR_BASELINES,
    VALID_MODES,
    OperatingMode,
    SimulatorConfig,
)

logger = logging.getLogger("aegis.simulator")


def build_asset_offsets(asset_id: int, seed: int) -> dict[str, float]:
    """Generate deterministic per-asset baseline offsets so assets never read identically."""
    rng = np.random.default_rng(seed + asset_id * 1009)
    offsets: dict[str, float] = {}
    for sensor_type, baseline in UCI_PUMP_SENSOR_BASELINES.items():
        # Small physical unit-to-unit calibration offset (~ +/- 0.5 std)
        offsets[sensor_type] = float(rng.normal(0.0, baseline.normal_std * 0.5))
    return offsets


def generate_cycle_readings(
    asset_id: int,
    mode: OperatingMode,
    cycle_index: int,
    total_cycles: int,
    rng: np.random.Generator,
    asset_offsets: dict[str, float],
    now_utc: Optional[datetime] = None,
    missing_drop_fraction: float = 0.35,
    delay_minutes_min: int = 15,
    delay_minutes_max: int = 45,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Synthesize one cycle of sensor readings for an asset in the requested mode."""
    current_time = now_utc or datetime.now(timezone.utc)
    timestamp = current_time

    if mode == "DELAYED_DATA":
        delay_mins = int(rng.integers(delay_minutes_min, delay_minutes_max + 1))
        timestamp = current_time - timedelta(minutes=delay_mins)

    degradation_progress = min(1.0, (cycle_index + 1) / max(1, total_cycles))
    sensor_names = list(UCI_PUMP_SENSOR_BASELINES.keys())
    dropped_sensors: list[str] = []

    if mode == "MISSING_DATA":
        n_drop = max(1, int(round(len(sensor_names) * missing_drop_fraction)))
        dropped_idx = rng.choice(len(sensor_names), size=n_drop, replace=False)
        dropped_sensors = [sensor_names[int(i)] for i in dropped_idx]
        sensor_names = [s for s in sensor_names if s not in dropped_sensors]

    anomaly_targets: set[str] = set()
    if mode == "ANOMALOUS":
        # Inject sudden faults on key pump health indicators (vibration, temp, flow, efficiency)
        candidate_faults = ["VS1", "TS1", "FS1", "SE", "PS1", "EPS1"]
        n_faults = int(rng.integers(2, 4))
        chosen = rng.choice(candidate_faults, size=n_faults, replace=False)
        anomaly_targets = {str(x) for x in chosen}

    readings: list[dict[str, Any]] = []
    for sensor_type in sensor_names:
        baseline = UCI_PUMP_SENSOR_BASELINES[sensor_type]
        offset = asset_offsets.get(sensor_type, 0.0)

        if mode == "ANOMALOUS" and sensor_type in anomaly_targets:
            noise = float(rng.normal(0.0, baseline.normal_std * 0.25))
            value = baseline.anomaly_value + noise
        else:
            noise_scale = baseline.normal_std * (1.0 + 0.75 * degradation_progress if mode == "DEGRADING" else 1.0)
            mean_shift = baseline.degradation_delta * degradation_progress if mode == "DEGRADING" else 0.0
            value = baseline.normal_mean + offset + mean_shift + float(rng.normal(0.0, noise_scale))

        # Clamp synthetic values inside physical transducer limits
        value = max(baseline.physical_min, min(baseline.physical_max, value))

        readings.append(
            {
                "sensor_type": sensor_type,
                "value": round(float(value), 4),
                "unit": baseline.unit,
                "timestamp": timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            }
        )

    metadata = {
        "mode": mode,
        "timestamp": timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "dropped_sensors": dropped_sensors,
        "anomaly_targets": sorted(anomaly_targets),
        "degradation_progress": round(degradation_progress, 3) if mode == "DEGRADING" else None,
    }
    return readings, metadata


class AegisSensorSimulator:
    """Stateful client that streams simulated telemetry into the AEGIS ingestion API."""

    def __init__(self, config: SimulatorConfig) -> None:
        config.validate()
        self.config = config
        self.session = requests.Session()
        self.base_url = config.api_base_url.rstrip("/")
        self._stop_requested = False
        self._token: Optional[str] = None
        self._rngs: dict[int, np.random.Generator] = {}
        self._offsets: dict[int, dict[str, float]] = {}

    def request_stop(self, *_args) -> None:
        logger.info("Shutdown signal received; stopping simulator safely after current step.")
        self._stop_requested = True

    def authenticate(self) -> str:
        resp = self.session.post(
            f"{self.base_url}/auth/login",
            json={"email": self.config.email, "password": self.config.password},
            timeout=self.config.request_timeout_seconds,
        )
        resp.raise_for_status()
        payload = resp.json()
        token = payload["data"]["access_token"]
        self._token = token
        self.session.headers.update({"Authorization": f"Bearer {token}"})
        logger.info("Authenticated simulator user '%s'.", self.config.email)
        return token

    def fetch_registered_assets(self) -> list[dict[str, Any]]:
        resp = self.session.get(
            f"{self.base_url}/assets",
            timeout=self.config.request_timeout_seconds,
        )
        resp.raise_for_status()
        assets = resp.json()["data"]["assets"]
        if not assets:
            raise RuntimeError("No registered assets found in AEGIS. Seed or register assets first.")
        return assets

    def _get_asset_rng(self, asset_id: int) -> tuple[np.random.Generator, dict[str, float]]:
        if asset_id not in self._rngs:
            self._rngs[asset_id] = np.random.default_rng(self.config.seed + asset_id * 313)
            self._offsets[asset_id] = build_asset_offsets(asset_id, self.config.seed)
        return self._rngs[asset_id], self._offsets[asset_id]

    def send_batch(
        self,
        asset_id: int,
        readings: list[dict[str, Any]],
        ingestion_id: str,
        source: str,
    ) -> requests.Response:
        return self.session.post(
            f"{self.base_url}/sensors/ingest",
            json={
                "asset_id": asset_id,
                "ingestion_id": ingestion_id,
                "source": source,
                "readings": readings,
            },
            timeout=self.config.request_timeout_seconds,
        )

    def run_edge_case_probes(self, asset_id: int) -> dict[str, Any]:
        """Verify API rejection of invalid sensor values and duplicate ingestion_id submissions."""
        results: dict[str, Any] = {}

        # 1. Invalid physical limit probe
        bad_limit_resp = self.session.post(
            f"{self.base_url}/sensors/ingest",
            json={
                "asset_id": asset_id,
                "sensor_type": "PS1",
                "value": -25.0,
                "unit": "bar",
                "source": "simulator_probe",
                "ingestion_id": f"sim-invalid-limit-{uuid.uuid4().hex[:8]}",
            },
            timeout=self.config.request_timeout_seconds,
        )
        results["invalid_physical_limit_status"] = bad_limit_resp.status_code
        logger.info(
            "Edge-case probe [invalid physical limit PS1=-25.0] -> HTTP %s",
            bad_limit_resp.status_code,
        )

        # 2. Non-numeric value probe
        bad_type_resp = self.session.post(
            f"{self.base_url}/sensors/ingest",
            json={
                "asset_id": asset_id,
                "sensor_type": "VS1",
                "value": "SENSOR_FAULT",
                "unit": "mm/s",
                "source": "simulator_probe",
                "ingestion_id": f"sim-invalid-type-{uuid.uuid4().hex[:8]}",
            },
            timeout=self.config.request_timeout_seconds,
        )
        results["invalid_non_numeric_status"] = bad_type_resp.status_code
        logger.info(
            "Edge-case probe [non-numeric VS1='SENSOR_FAULT'] -> HTTP %s",
            bad_type_resp.status_code,
        )

        # 3. Duplicate submission idempotency probe
        dup_key = f"sim-idem-probe-{uuid.uuid4().hex[:10]}"
        first_resp = self.session.post(
            f"{self.base_url}/sensors/ingest",
            json={
                "asset_id": asset_id,
                "sensor_type": "PS1",
                "value": 158.75,
                "unit": "bar",
                "source": "simulator_probe",
                "ingestion_id": dup_key,
            },
            timeout=self.config.request_timeout_seconds,
        )
        second_resp = self.session.post(
            f"{self.base_url}/sensors/ingest",
            json={
                "asset_id": asset_id,
                "sensor_type": "PS1",
                "value": 158.75,
                "unit": "bar",
                "source": "simulator_probe",
                "ingestion_id": dup_key,
            },
            timeout=self.config.request_timeout_seconds,
        )
        results["duplicate_first_status"] = first_resp.status_code
        results["duplicate_second_status"] = second_resp.status_code
        logger.info(
            "Edge-case probe [idempotency key=%s] -> first HTTP %s, duplicate HTTP %s",
            dup_key,
            first_resp.status_code,
            second_resp.status_code,
        )
        return results

    def run(self) -> dict[str, Any]:
        """Run the simulation loop across registered assets until cycles finish or stopped."""
        self.authenticate()
        assets = self.fetch_registered_assets()
        logger.info("Discovered %d registered asset(s).", len(assets))

        summary: dict[str, Any] = {
            "assets_simulated": [a["id"] for a in assets],
            "cycles_completed": 0,
            "total_readings_ingested": 0,
            "total_alerts_triggered": 0,
            "modes_executed": [],
            "edge_case_probes": None,
        }

        default_rotation = list(VALID_MODES)

        for cycle in range(self.config.cycles):
            if self._stop_requested:
                break

            for idx, asset in enumerate(assets):
                if self._stop_requested:
                    break

                asset_id = int(asset["id"])
                mode = self.config.asset_modes.get(
                    asset_id, default_rotation[(idx + cycle) % len(default_rotation)]
                )
                rng, offsets = self._get_asset_rng(asset_id)

                readings, meta = generate_cycle_readings(
                    asset_id=asset_id,
                    mode=mode,
                    cycle_index=cycle,
                    total_cycles=self.config.cycles,
                    rng=rng,
                    asset_offsets=offsets,
                    missing_drop_fraction=self.config.missing_drop_fraction,
                    delay_minutes_min=self.config.delay_minutes_min,
                    delay_minutes_max=self.config.delay_minutes_max,
                )

                ingestion_id = f"sim-a{asset_id}-c{cycle}-{uuid.uuid4().hex[:8]}"
                resp = self.send_batch(
                    asset_id=asset_id,
                    readings=readings,
                    ingestion_id=ingestion_id,
                    source=f"simulator:{mode.lower()}",
                )
                resp.raise_for_status()
                body = resp.json()["data"]

                summary["total_readings_ingested"] += body["ingested_count"]
                summary["total_alerts_triggered"] += body["alerts_triggered"]
                if mode not in summary["modes_executed"]:
                    summary["modes_executed"].append(mode)

                logger.info(
                    "Cycle %d/%d | Asset %s (%s) | mode=%s | ingested=%d | alerts=%d | dropped=%s | anomalies=%s",
                    cycle + 1,
                    self.config.cycles,
                    asset["asset_code"],
                    asset_id,
                    mode,
                    body["ingested_count"],
                    body["alerts_triggered"],
                    meta["dropped_sensors"] or "none",
                    meta["anomaly_targets"] or "none",
                )

            summary["cycles_completed"] += 1
            if cycle + 1 < self.config.cycles and not self._stop_requested and self.config.interval_seconds > 0:
                # Sleep in short increments so SIGINT/SIGTERM stops promptly
                remaining = self.config.interval_seconds
                while remaining > 0 and not self._stop_requested:
                    step = min(0.25, remaining)
                    import time

                    time.sleep(step)
                    remaining -= step

        if self.config.verify_edge_cases and not self._stop_requested:
            summary["edge_case_probes"] = self.run_edge_case_probes(int(assets[0]["id"]))

        return summary


def _parse_asset_modes(raw_pairs: list[str]) -> dict[int, OperatingMode]:
    mapping: dict[int, OperatingMode] = {}
    for pair in raw_pairs:
        if "=" not in pair:
            raise ValueError(f"Expected ASSET_ID=MODE format, got '{pair}'.")
        raw_id, raw_mode = pair.split("=", 1)
        mapping[int(raw_id.strip())] = raw_mode.strip().upper()  # type: ignore[assignment]
    return mapping


def main(argv: Optional[list[str]] = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    parser = argparse.ArgumentParser(description="AEGIS Industrial Hydraulic Sensor Simulator")
    parser.add_argument("--api-url", default=None, help="AEGIS API base URL (default: env or http://localhost:5000/api)")
    parser.add_argument("--email", default=None, help="ADMIN email for API authentication")
    parser.add_argument("--password", default=None, help="ADMIN password for API authentication")
    parser.add_argument("--cycles", type=int, default=5, help="Number of simulation cycles to run")
    parser.add_argument("--interval", type=float, default=1.0, help="Seconds between cycles")
    parser.add_argument("--seed", type=int, default=42, help="Reproducible random seed")
    parser.add_argument(
        "--asset-mode",
        action="append",
        default=[],
        help="Pin an asset to a specific mode, e.g. --asset-mode 1=DEGRADING",
    )
    parser.add_argument(
        "--verify-edge-cases",
        action="store_true",
        help="Run invalid-value and duplicate-idempotency verification probes",
    )
    args = parser.parse_args(argv)

    cfg = SimulatorConfig(
        seed=args.seed,
        interval_seconds=args.interval,
        cycles=args.cycles,
        verify_edge_cases=args.verify_edge_cases,
        asset_modes=_parse_asset_modes(args.asset_mode),
    )
    if args.api_url:
        cfg.api_base_url = args.api_url
    if args.email:
        cfg.email = args.email
    if args.password:
        cfg.password = args.password

    simulator = AegisSensorSimulator(cfg)
    signal.signal(signal.SIGINT, simulator.request_stop)
    signal.signal(signal.SIGTERM, simulator.request_stop)

    summary = simulator.run()
    logger.info("Simulation finished: %s", summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
