import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { assetsApi, sensorsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import { EmptyState, ErrorState } from "../components/ui/States";

const SENSOR_CHANNELS = [
  "PS1",
  "PS2",
  "PS3",
  "PS5",
  "EPS1",
  "FS1",
  "FS2",
  "TS1",
  "TS2",
  "VS1",
  "CE",
  "CP",
  "SE",
];

export default function SensorsPage() {
  const [assets, setAssets] = useState([]);
  const [selectedAssetId, setSelectedAssetId] = useState("");
  const [selectedSensor, setSelectedSensor] = useState("PS1");
  const [readings, setReadings] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    assetsApi
      .list()
      .then((data) => {
        setAssets(data);
        if (data.length > 0) {
          setSelectedAssetId(String(data[0].id));
        } else {
          setLoading(false);
        }
      })
      .catch((err) => {
        setError(err.message || "Failed to load assets.");
        setLoading(false);
      });
  }, []);

  const loadTelemetry = useCallback(async () => {
    if (!selectedAssetId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await sensorsApi.getHistory(selectedAssetId, {
        sensor_type: selectedSensor,
        limit: 60,
      });
      setReadings(data);
    } catch (err) {
      setError(err.message || "Failed to load sensor readings.");
    } finally {
      setLoading(false);
    }
  }, [selectedAssetId, selectedSensor]);

  useEffect(() => {
    loadTelemetry();
  }, [loadTelemetry]);

  const chartData = useMemo(
    () =>
      [...readings].reverse().map((r) => ({
        time: new Date(r.timestamp).toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        }),
        value: r.value,
      })),
    [readings]
  );

  const columns = [
    {
      key: "timestamp",
      label: "Timestamp (UTC)",
      render: (r) => new Date(r.timestamp).toISOString(),
    },
    { key: "sensor_type", label: "Channel" },
    {
      key: "value",
      label: "Value",
      render: (r) => (
        <span className="font-medium text-teal-300 tabular-nums">
          {Number(r.value).toFixed(3)} {r.unit}
        </span>
      ),
    },
    { key: "source", label: "Source" },
    { key: "ingestion_id", label: "Ingestion ID" },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Sensor Telemetry Monitoring</h2>
          <p className="text-xs text-slate-400">
            Inspect time-series hydraulic pressure, motor power, flow, temperature, and vibration.
          </p>
        </div>
        <button
          type="button"
          onClick={loadTelemetry}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <select
          value={selectedAssetId}
          onChange={(e) => setSelectedAssetId(e.target.value)}
          className="px-3.5 py-2.5 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100"
        >
          {assets.length === 0 ? (
            <option value="">No registered assets</option>
          ) : (
            assets.map((a) => (
              <option key={a.id} value={a.id}>
                {a.asset_code} — {a.name}
              </option>
            ))
          )}
        </select>

        <select
          value={selectedSensor}
          onChange={(e) => setSelectedSensor(e.target.value)}
          className="px-3.5 py-2.5 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100"
        >
          {SENSOR_CHANNELS.map((ch) => (
            <option key={ch} value={ch}>
              Channel: {ch}
            </option>
          ))}
        </select>
      </div>

      {error ? <ErrorState message={error} onRetry={loadTelemetry} /> : null}

      <div className="bg-navy-900 border border-navy-700 rounded-xl p-5">
        <h3 className="text-sm font-semibold text-slate-200 mb-4">
          {selectedSensor} Time Series
        </h3>
        {chartData.length === 0 && !loading ? (
          <EmptyState
            title="No telemetry points for this channel"
            description="Run the sensor simulator or select another asset/channel."
          />
        ) : (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1A2642" />
                <XAxis dataKey="time" stroke="#94A3B8" fontSize={11} />
                <YAxis stroke="#94A3B8" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B1120",
                    borderColor: "#243456",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="value"
                  stroke="#14B8A6"
                  strokeWidth={2}
                  dot={{ r: 2.5, fill: "#14B8A6" }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      <DataTable
        columns={columns}
        rows={readings}
        loading={loading}
        error={null}
        emptyTitle="No readings stored"
        emptyDescription="Ingest readings via POST /api/sensors/ingest or the AEGIS simulator."
      />
    </div>
  );
}
