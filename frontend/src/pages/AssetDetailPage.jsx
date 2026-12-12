import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, RefreshCw } from "lucide-react";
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
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";

export default function AssetDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [asset, setAsset] = useState(null);
  const [latest, setLatest] = useState([]);
  const [history, setHistory] = useState([]);
  const [selectedSensor, setSelectedSensor] = useState("PS1");
  const [loading, setLoading] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [error, setError] = useState(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [assetData, latestData] = await Promise.all([
        assetsApi.get(id),
        sensorsApi.getLatest(id),
      ]);
      setAsset(assetData);
      setLatest(latestData);

      setSelectedSensor((prev) =>
        latestData.some((r) => r.sensor_type === prev)
          ? prev
          : latestData[0]?.sensor_type || "PS1"
      );
    } catch (err) {
      setError(err.message || "Failed to load asset details.");
    } finally {
      setLoading(false);
    }
  }, [id]);

  const loadHistory = useCallback(async () => {
    if (!id || !selectedSensor) return;
    setHistoryLoading(true);
    try {
      const historyData = await sensorsApi.getHistory(id, {
        sensor_type: selectedSensor,
        limit: 50,
      });
      setHistory(historyData);
    } catch (err) {
      setError(err.message || "Failed to load sensor history.");
    } finally {
      setHistoryLoading(false);
    }
  }, [id, selectedSensor]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const chartData = useMemo(
    () =>
      [...history]
        .reverse()
        .map((r) => ({
          time: new Date(r.timestamp).toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
          }),
          value: r.value,
        })),
    [history]
  );

  if (loading) {
    return <LoadingState message="Loading asset profile and sensor history..." />;
  }

  if (error) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => navigate("/assets")}
          className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-teal-300"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Assets</span>
        </button>
        <ErrorState message={error} onRetry={loadDetail} />
      </div>
    );
  }

  if (!asset) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => navigate("/assets")}
            className="p-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-slate-300"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center gap-2.5 flex-wrap">
              <h2 className="text-lg font-semibold text-slate-100">{asset.name}</h2>
              <StatusBadge value={asset.status} />
              <StatusBadge value={asset.criticality} />
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              {asset.asset_code} · {asset.asset_type} · {asset.location}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={loadDetail}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {/* Metadata card */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 bg-navy-900 border border-navy-700 rounded-xl p-4 text-sm">
        <div>
          <p className="text-xs text-slate-400">Manufacturer</p>
          <p className="font-medium text-slate-100 mt-0.5">{asset.manufacturer || "—"}</p>
        </div>
        <div>
          <p className="text-xs text-slate-400">Model</p>
          <p className="font-medium text-slate-100 mt-0.5">{asset.model || "—"}</p>
        </div>
        <div>
          <p className="text-xs text-slate-400">Installation Date</p>
          <p className="font-medium text-slate-100 mt-0.5">{asset.installation_date || "—"}</p>
        </div>
        <div>
          <p className="text-xs text-slate-400">Registered At</p>
          <p className="font-medium text-slate-100 mt-0.5">
            {asset.created_at ? new Date(asset.created_at).toLocaleDateString() : "—"}
          </p>
        </div>
      </div>

      {/* Latest sensor cards */}
      <div>
        <h3 className="text-sm font-semibold text-slate-200 mb-3">Latest Sensor Readings</h3>
        {latest.length === 0 ? (
          <EmptyState
            title="No telemetry recorded"
            description="Ingest sensor readings for this asset to inspect live channel values."
          />
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            {latest.map((r) => {
              const active = r.sensor_type === selectedSensor;
              return (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setSelectedSensor(r.sensor_type)}
                  className={`text-left p-3.5 rounded-xl border transition-colors ${
                    active
                      ? "bg-teal-500/10 border-teal-500/50"
                      : "bg-navy-900 border-navy-700 hover:border-navy-600"
                  }`}
                >
                  <p className="text-xs font-medium text-slate-400">{r.sensor_type}</p>
                  <p className="text-lg font-semibold text-slate-100 mt-1 tabular-nums">
                    {Number(r.value).toFixed(2)}{" "}
                    <span className="text-xs text-slate-400 font-normal">{r.unit}</span>
                  </p>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Trend Chart */}
      <div className="bg-navy-900 border border-navy-700 rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold text-slate-200">
            Recent Trend: {selectedSensor}
          </h3>
          <span className="text-xs text-slate-400">
            {historyLoading ? "Updating..." : `${chartData.length} sample(s)`}
          </span>
        </div>
        {chartData.length === 0 ? (
          <EmptyState
            title="No historical trend points"
            description={`No readings recorded yet for channel ${selectedSensor}.`}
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
                  dot={{ r: 3, fill: "#14B8A6" }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </div>
  );
}
