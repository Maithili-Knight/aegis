import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, BrainCircuit, Play, RefreshCw } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { assetsApi, predictionsApi, sensorsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

export default function AssetDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { hasRole } = useAuth();
  const canRunPrediction = hasRole("ADMIN", "MAINTENANCE_MANAGER");

  const [asset, setAsset] = useState(null);
  const [latest, setLatest] = useState([]);
  const [history, setHistory] = useState([]);
  const [latestPrediction, setLatestPrediction] = useState(null);
  const [predictionHistory, setPredictionHistory] = useState([]);
  const [selectedSensor, setSelectedSensor] = useState("PS1");
  const [loading, setLoading] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [runningPred, setRunningPred] = useState(false);
  const [predNotice, setPredNotice] = useState(null);
  const [error, setError] = useState(null);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [assetData, latestData, predHist] = await Promise.all([
        assetsApi.get(id),
        sensorsApi.getLatest(id),
        predictionsApi.getHistory(id, { limit: 20 }),
      ]);
      setAsset(assetData);
      setLatest(latestData);
      setPredictionHistory(predHist);
      setLatestPrediction(predHist[0] || null);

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

  const handleRunPrediction = async (allowStale = false) => {
    setRunningPred(true);
    setPredNotice(null);
    try {
      await predictionsApi.run(id, allowStale ? { allow_stale: true } : {});
      await loadDetail();
    } catch (err) {
      setPredNotice({
        code: err.code,
        message: err.message || "Prediction failed.",
        isStale: err.code === "STALE_SENSOR_DATA",
      });
    } finally {
      setRunningPred(false);
    }
  };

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

  const predictionColumns = [
    {
      key: "prediction_timestamp",
      label: "Timestamp (UTC)",
      render: (r) => new Date(r.prediction_timestamp).toLocaleString(),
    },
    {
      key: "predicted_condition",
      label: "Condition",
      render: (r) => <StatusBadge value={r.predicted_condition} />,
    },
    {
      key: "derived_health_score",
      label: "Health Index",
      render: (r) => <span className="tabular-nums font-medium">{r.derived_health_score}/100</span>,
    },
    {
      key: "anomaly_status",
      label: "Anomaly",
      render: (r) => (
        <StatusBadge
          value={r.anomaly_status?.is_anomaly ? r.anomaly_status?.anomaly_type : "NORMAL"}
        />
      ),
    },
    {
      key: "data_validity_status",
      label: "Data Validity",
      render: (r) => <StatusBadge value={r.data_validity_status} />,
    },
    { key: "model_version", label: "Version" },
  ];

  if (loading) {
    return <LoadingState message="Loading asset profile, predictions, and sensor history..." />;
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

        <div className="flex items-center gap-2 flex-wrap">
          {canRunPrediction ? (
            <button
              type="button"
              disabled={runningPred}
              onClick={() => handleRunPrediction(false)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-60"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{runningPred ? "Running..." : "Run Prediction"}</span>
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => navigate(`/ai-insights?assetId=${asset.id}`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-teal-300"
          >
            <BrainCircuit className="w-3.5 h-3.5" />
            <span>SHAP Insights</span>
          </button>
          <button
            type="button"
            onClick={loadDetail}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {predNotice ? (
        <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="text-xs text-amber-100">
            <p className="font-semibold">{predNotice.code || "Prediction Notice"}</p>
            <p className="mt-0.5 text-amber-200/80">{predNotice.message}</p>
          </div>
          {predNotice.isStale && canRunPrediction ? (
            <button
              type="button"
              onClick={() => handleRunPrediction(true)}
              className="px-3 py-1.5 rounded-lg bg-amber-500/20 border border-amber-400/40 text-xs font-medium text-amber-100 hover:bg-amber-500/30 self-start sm:self-auto"
            >
              Run Anyway (Flag Stale)
            </button>
          ) : null}
        </div>
      ) : null}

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

      {/* Latest Predictive Health & Anomaly Card */}
      <div className="bg-navy-900 border border-navy-700 rounded-xl p-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-4">
          <h3 className="text-sm font-semibold text-slate-200">
            Latest Predictive Health & Anomaly Assessment
          </h3>
          {latestPrediction ? (
            <span className="text-xs text-slate-400">
              Model {latestPrediction.model_version} ·{" "}
              {new Date(latestPrediction.prediction_timestamp).toLocaleString()}
            </span>
          ) : null}
        </div>

        {!latestPrediction ? (
          <EmptyState
            title="No ML prediction generated yet"
            description={
              canRunPrediction
                ? "Click 'Run Prediction' above to score recent DB sensor telemetry."
                : "An administrator or maintenance manager can run an ML assessment for this asset."
            }
          />
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="p-3.5 rounded-lg bg-navy-950 border border-navy-800">
                <p className="text-xs text-slate-400">Predicted Condition</p>
                <div className="mt-1.5">
                  <StatusBadge value={latestPrediction.predicted_condition} />
                </div>
              </div>
              <div className="p-3.5 rounded-lg bg-navy-950 border border-navy-800">
                <p className="text-xs text-slate-400">Derived Health Score</p>
                <p className="text-xl font-bold text-teal-300 mt-1 tabular-nums">
                  {latestPrediction.derived_health_score}{" "}
                  <span className="text-xs text-slate-400 font-normal">/ 100</span>
                </p>
              </div>
              <div className="p-3.5 rounded-lg bg-navy-950 border border-navy-800">
                <p className="text-xs text-slate-400">Anomaly Status</p>
                <div className="mt-1.5 flex items-center gap-2 flex-wrap">
                  <StatusBadge
                    value={
                      latestPrediction.anomaly_status?.is_anomaly
                        ? latestPrediction.anomaly_status?.anomaly_type
                        : "NORMAL"
                    }
                  />
                  <span className="text-xs text-slate-400 tabular-nums">
                    score: {latestPrediction.anomaly_status?.anomaly_score}
                  </span>
                </div>
              </div>
              <div className="p-3.5 rounded-lg bg-navy-950 border border-navy-800">
                <p className="text-xs text-slate-400">Data Validity</p>
                <div className="mt-1.5">
                  <StatusBadge value={latestPrediction.data_validity_status} />
                </div>
              </div>
            </div>

            <div className="p-3.5 rounded-lg bg-navy-950/70 border border-navy-800 text-xs text-slate-300 space-y-1">
              <p>{latestPrediction.explanation}</p>
              <p className="text-[11px] text-slate-500">{latestPrediction.score_disclaimer}</p>
            </div>
          </div>
        )}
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

      {/* Prediction History */}
      <div className="space-y-3">
        <h3 className="text-sm font-semibold text-slate-200">Prediction History</h3>
        <DataTable
          columns={predictionColumns}
          rows={predictionHistory}
          loading={false}
          emptyTitle="No prediction history"
          emptyDescription="Persisted ML predictions for this asset will appear here."
        />
      </div>
    </div>
  );
}
