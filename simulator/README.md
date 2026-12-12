# AEGIS Industrial Hydraulic Pump Sensor Simulator

## Purpose

The AEGIS simulator streams multi-sensor telemetry into `POST /api/sensors/ingest` for registered industrial pump assets across five operating modes plus validation/idempotency probes.

> **Important Distinction**: While baseline sensor types, units, and healthy mean/standard deviation values are grounded in our exploratory analysis of the UCI Condition Monitoring of Hydraulic Systems dataset (ID 447), all streamed telemetry values, per-asset offsets, degradation ramps, sudden fault spikes, missing-sensor dropouts, and delayed timestamps are **synthetic operational simulations** — not real field measurements.

---

## Grounded Dataset Baselines vs. Synthetic Simulation Assumptions

### Grounded in UCI Hydraulic Systems Dataset (`internal_pump_leakage == 0`)
- **Sensor channels & units**: `PS1`, `PS2`, `PS3`, `PS5` (`bar`), `EPS1` (`W`), `FS1`, `FS2` (`l/min`), `TS1`, `TS2` (`C`), `VS1` (`mm/s`), `CE` (`%`), `CP` (`kW`), `SE` (`%`).
- **Healthy baselines** (observed cycle means in `ml/dataset_report.md`): e.g. `PS1 ≈ 159.09 bar`, `EPS1 ≈ 2467.50 W`, `FS1 ≈ 6.60 l/min`, `VS1 ≈ 0.605 mm/s`, `SE ≈ 59.16 %`.

### Synthetic Simulation Assumptions (`simulator/config.py`)
1. **Per-Asset Calibration Offsets**: Each asset receives a deterministic baseline offset (`±0.5 * normal_std`) seeded by `seed + asset_id * 1009` so multiple pumps never emit identical streams.
2. **Degradation Trajectory (`DEGRADING`)**: Linear ramp `progress = (cycle + 1) / total_cycles` increasing motor power (`EPS1 +160 W`), oil temperature (`TS1 +8.5 C`), and vibration (`VS1 +0.28 mm/s`) while lowering efficiency (`SE -16%`) and flow (`FS1 -1.45 l/min`), accompanied by widening signal variance (`1.75x` at `progress = 1.0`).
3. **Sudden Fault Injection (`ANOMALOUS`)**: Randomly faults 2–3 critical pump indicators per cycle (`VS1 ≈ 1.75 mm/s`, `TS1 ≈ 59.8 C`, `FS1 ≈ 1.45 l/min`, `SE ≈ 28.5 %`, `PS1 ≈ 194.5 bar`, `EPS1 ≈ 2910 W`) to trigger threshold alerts.
4. **Missing Telemetry (`MISSING_DATA`)**: Drops `35%` of channels at random per cycle to simulate partial sensor outages.
5. **Delayed Telemetry (`DELAYED_DATA`)**: Backdates reading UTC timestamps by `15–45` minutes to test out-of-order ingestion and latest-timestamp resolution.

---

## Usage

Run from the repository root (`aegis/`) using the backend virtual environment:

```powershell
$env:AEGIS_SIM_EMAIL="admin@aegis.local"
$env:AEGIS_SIM_PASSWORD="your-admin-password"
backend\.venv\Scripts\python.exe -m simulator.sensor_simulator --cycles 5 --interval 1.0 --verify-edge-cases
```

Optional per-asset mode pinning:

```powershell
backend\.venv\Scripts\python.exe -m simulator.sensor_simulator `
  --cycles 5 --interval 0.5 `
  --asset-mode 1=NORMAL `
  --asset-mode 2=DEGRADING `
  --asset-mode 3=ANOMALOUS
```

Press `Ctrl+C` (`SIGINT`) or send `SIGTERM` to stop the simulator gracefully after the active cycle completes.
