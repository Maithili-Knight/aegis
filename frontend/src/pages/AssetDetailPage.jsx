import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Bell,
  BrainCircuit,
  ClipboardList,
  Cpu,
  HeartPulse,
  Play,
  Radar,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  alertsApi,
  assetsApi,
  predictionsApi,
  sensorsApi,
  workOrdersApi,
} from "../api/services";
import DataTable from "../components/ui/DataTable";
import SectionCard from "../components/ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { useRealtimeRefresh } from "../context/RealtimeContext";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import {
  formatDateTime,
  parseAlertDescription,
  parseDiagnosticBullets,
  recommendedAlertAction,
} from "../utils/diagnostics";

const CLASS_NAMES = {
  0: "Class 0 — No Leakage",
  1: "Class 1 — Weak Leakage",
  2: "Class 2 — Severe Leakage",
};

const QUICK_NAV = [
  { id: "overview", label: "1. Overview" },
  { id: "health", label: "2. Health" },
  { id: "sensors", label: "3. Sensors" },
  { id: "prediction", label: "4. AI Prediction" },
  { id: "anomaly", label: "5. Anomaly" },
  { id: "shap", label: "6. SHAP" },
  { id: "alerts", label: "7. Alerts" },
  { id: "maintenance", label: "8. Maintenance" },
];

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
  const [assetAlerts, setAssetAlerts] = useState([]);
  const [assetWorkOrders, setAssetWorkOrders] = useState([]);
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
      const [assetData, latestData, predHist, alertRows, woRows] = await Promise.all([
        assetsApi.get(id),
        sensorsApi.getLatest(id),
        predictionsApi.getHistory(id, { limit: 20 }),
        alertsApi.list({ asset_id: id, limit: 30 }).catch(() => []),
        workOrdersApi.list({ asset_id: id, limit: 30 }).catch(() => []),
      ]);
      setAsset(assetData);
      setLatest(latestData);
      setPredictionHistory(predHist);
      setLatestPrediction(predHist[0] || null);
      setAssetAlerts(alertRows || []);
      setAssetWorkOrders(woRows || []);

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

  useRealtimeRefresh(
    [
      "sensor.ingested",
      "prediction.generated",
      "alert.created",
      "alert.updated",
      "work_order.created",
      "work_order.status_changed",
    ],
    (ev) => {
      if (Number(ev?.data?.asset_id) === Number(id)) {
        loadDetail();
        loadHistory();
      }
    }
  );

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
      [...history].reverse().map((r) => ({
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
      render: (r) => <span className="tabular-nums text-xs">{formatDateTime(r.prediction_timestamp)}</span>,
    },
    {
      key: "predicted_condition",
      label: "Condition",
      render: (r) => <StatusBadge value={r.predicted_condition} />,
    },
    {
      key: "derived_health_score",
      label: "Health Index",
      render: (r) => (
        <span className="tabular-nums font-semibold">{r.derived_health_score} / 100</span>
      ),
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
    { key: "model_version", label: "Model" },
  ];

  const alertColumns = [
    {
      key: "created_at",
      label: "Timestamp",
      tdClassName: "whitespace-normal w-36",
      render: (r) => (
        <span className="text-xs text-slate-300 tabular-nums">{formatDateTime(r.created_at)}</span>
      ),
    },
    {
      key: "severity",
      label: "Severity",
      render: (r) => <StatusBadge value={r.severity} />,
    },
    {
      key: "alert_type",
      label: "Type",
      tdClassName: "whitespace-normal max-w-[160px] text-xs font-mono break-words",
    },
    {
      key: "description",
      label: "Detection Summary",
      tdClassName: "whitespace-normal min-w-[220px] max-w-[360px]",
      render: (r) => {
        const parsed = parseAlertDescription(r.description);
        return (
          <div className="text-xs space-y-1">
            <p className="text-slate-200">{parsed.headline}</p>
            <p className="text-[11px] text-teal-300/90">
              Recommended: {recommendedAlertAction(r)}
            </p>
          </div>
        );
      },
    },
    {
      key: "status",
      label: "Status",
      render: (r) => <StatusBadge value={r.status} />,
    },
  ];

  const workOrderColumns = [
    {
      key: "id",
      label: "Work Order",
      tdClassName: "whitespace-normal min-w-[180px]",
      render: (r) => (
        <div>
          <p className="text-xs font-semibold text-teal-300">
            WO #{r.id} {r.title ? `— ${r.title}` : ""}
          </p>
          <p className="text-[11px] text-slate-400 line-clamp-1">{r.description}</p>
        </div>
      ),
    },
    {
      key: "priority",
      label: "Priority",
      render: (r) => <StatusBadge value={r.priority} />,
    },
    {
      key: "status",
      label: "Status",
      render: (r) => <StatusBadge value={r.status} />,
    },
    {
      key: "assigned_to_name",
      label: "Technician",
      render: (r) => (
        <span className="text-xs text-slate-300">{r.assigned_to_name || "Unassigned"}</span>
      ),
    },
    {
      key: "updated_at",
      label: "Updated",
      render: (r) => (
        <span className="text-xs text-slate-400 tabular-nums">
          {formatDateTime(r.updated_at || r.created_at)}
        </span>
      ),
    },
  ];

  if (loading) {
    return <LoadingState message="Loading asset profile, predictions, alerts, and telemetry..." />;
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

  const hasSimulatedTelemetry = latest.some((r) => r.is_simulated);
  const parsedDiagnostic = parseDiagnosticBullets(latestPrediction?.explanation);
  const healthScore = latestPrediction
    ? Number(latestPrediction.derived_health_score) || 0
    : null;
  const anomalyScore = latestPrediction?.anomaly_status
    ? Number(latestPrediction.anomaly_status.anomaly_score) || 0
    : null;
  const shapFeatures = latestPrediction?.top_contributing_features || [];
  const maxAbsShap = shapFeatures.reduce(
    (mx, item) => Math.max(mx, Math.abs(Number(item.shap_contribution) || 0)),
    0.0001
  );

  return (
    <div className="space-y-5">
      {/* Top Action Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => navigate("/assets")}
            className="p-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-slate-300 shrink-0"
            aria-label="Back to Assets"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-lg font-semibold text-slate-100 truncate">{asset.name}</h2>
              <StatusBadge value={asset.status} />
              <StatusBadge value={asset.criticality} />
            </div>
            <p className="text-xs text-slate-400 mt-0.5 font-mono">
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
            <span>Full AI Insights</span>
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

      {/* Section Quick-Jump Bar */}
      <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
        {QUICK_NAV.map((item) => (
          <a
            key={item.id}
            href={`#${item.id}`}
            className="px-2.5 py-1.5 rounded-lg bg-navy-900 border border-navy-700 hover:border-teal-500/40 text-[11px] font-medium text-slate-300 hover:text-teal-300 whitespace-nowrap"
          >
            {item.label}
          </a>
        ))}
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

      {/* 1. Asset Overview */}
      <SectionCard
        id="overview"
        title="1. Asset Overview"
        subtitle="Equipment specification, deployment location, and operational classification"
        icon={Cpu}
      >
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
          <div className="p-3 rounded-lg bg-navy-950/70 border border-navy-800">
            <p className="text-slate-400">Asset Code</p>
            <p className="font-mono font-semibold text-teal-300 mt-1">{asset.asset_code}</p>
          </div>
          <div className="p-3 rounded-lg bg-navy-950/70 border border-navy-800">
            <p className="text-slate-400">Equipment Type</p>
            <p className="font-medium text-slate-100 mt-1">{asset.asset_type}</p>
          </div>
          <div className="p-3 rounded-lg bg-navy-950/70 border border-navy-800">
            <p className="text-slate-400">Manufacturer / Model</p>
            <p className="font-medium text-slate-100 mt-1">
              {[asset.manufacturer, asset.model].filter(Boolean).join(" · ") || "—"}
            </p>
          </div>
          <div className="p-3 rounded-lg bg-navy-950/70 border border-navy-800">
            <p className="text-slate-400">Location & Install Date</p>
            <p className="font-medium text-slate-100 mt-1">
              {asset.location}
              {asset.installation_date ? ` (${asset.installation_date})` : ""}
            </p>
          </div>
        </div>
      </SectionCard>

      {/* 2. Current Health */}
      <SectionCard
        id="health"
        title="2. Current Health Status"
        subtitle="Heuristic asset health snapshot and telemetry ingestion provenance"
        icon={HeartPulse}
        badge={
          hasSimulatedTelemetry ? (
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/10 border border-amber-500/30 text-amber-200">
              Simulated Telemetry Present
            </span>
          ) : null
        }
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-3.5 rounded-xl bg-navy-950/80 border border-navy-800">
            <p className="text-xs text-slate-400">Operational Status</p>
            <div className="mt-2 flex items-center gap-2">
              <StatusBadge value={asset.status} />
              <StatusBadge value={asset.criticality} />
            </div>
          </div>

          <div className="p-3.5 rounded-xl bg-navy-950/80 border border-navy-800">
            <p className="text-xs text-slate-400">Heuristic Health Index</p>
            {healthScore !== null ? (
              <div className="mt-1.5 space-y-1.5">
                <p
                  className={`text-xl font-bold tabular-nums ${
                    healthScore >= 70
                      ? "text-emerald-300"
                      : healthScore >= 40
                      ? "text-amber-300"
                      : "text-red-400"
                  }`}
                >
                  {healthScore.toFixed(2)}{" "}
                  <span className="text-xs text-slate-400 font-normal">/ 100</span>
                </p>
                <div className="h-1.5 rounded-full bg-navy-800 overflow-hidden">
                  <div
                    className={`h-full ${
                      healthScore >= 70
                        ? "bg-emerald-500"
                        : healthScore >= 40
                        ? "bg-amber-400"
                        : "bg-red-500"
                    }`}
                    style={{ width: `${Math.min(100, Math.max(0, healthScore))}%` }}
                  />
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500 mt-2">Not yet scored</p>
            )}
          </div>

          <div className="p-3.5 rounded-xl bg-navy-950/80 border border-navy-800">
            <p className="text-xs text-slate-400">Telemetry Channels Active</p>
            <p className="text-xl font-bold text-slate-100 mt-1.5 tabular-nums">
              {latest.length}
            </p>
            <p className="text-[11px] text-slate-400 mt-1">
              {hasSimulatedTelemetry ? "Includes SIMULATED source streams" : "Ingested channels"}
            </p>
          </div>

          <div className="p-3.5 rounded-xl bg-navy-950/80 border border-navy-800">
            <p className="text-xs text-slate-400">Open Alerts / Active WOs</p>
            <p className="text-xl font-bold text-slate-100 mt-1.5 tabular-nums">
              {assetAlerts.filter((a) => a.status === "OPEN").length}{" "}
              <span className="text-xs font-normal text-slate-400">alerts</span> ·{" "}
              {
                assetWorkOrders.filter(
                  (w) => w.status !== "COMPLETED" && w.status !== "CANCELLED"
                ).length
              }{" "}
              <span className="text-xs font-normal text-slate-400">WOs</span>
            </p>
          </div>
        </div>
      </SectionCard>

      {/* 3. Latest Sensor Readings & Trend */}
      <SectionCard
        id="sensors"
        title="3. Latest Sensor Readings & Channel Trend"
        subtitle="Select any sensor tile to plot recent time-series history"
        icon={Activity}
        action={
          <Link to="/sensors" className="text-xs text-teal-300 hover:text-teal-200 font-medium">
            Open Full Sensor Monitor →
          </Link>
        }
      >
        {latest.length === 0 ? (
          <EmptyState
            title="No telemetry recorded"
            description="Ingest sensor readings for this asset to inspect live channel values."
          />
        ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
              {latest.map((r) => {
                const active = r.sensor_type === selectedSensor;
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => setSelectedSensor(r.sensor_type)}
                    className={`text-left p-3 rounded-xl border transition-colors ${
                      active
                        ? "bg-teal-500/10 border-teal-500/50"
                        : "bg-navy-950/70 border-navy-800 hover:border-navy-600"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-xs font-mono font-semibold text-slate-300">
                        {r.sensor_type}
                      </span>
                      {r.is_simulated ? (
                        <span className="text-[9px] px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-300 border border-amber-500/25">
                          SIM
                        </span>
                      ) : null}
                    </div>
                    <p className="text-base font-bold text-slate-100 mt-1 tabular-nums">
                      {Number(r.value).toFixed(2)}{" "}
                      <span className="text-[11px] text-slate-400 font-normal">{r.unit}</span>
                    </p>
                  </button>
                );
              })}
            </div>

            <div className="p-4 rounded-xl bg-navy-950/60 border border-navy-800">
              <div className="flex items-center justify-between mb-3">
                <p className="text-xs font-semibold text-slate-200">
                  Channel Trend: <span className="text-teal-300 font-mono">{selectedSensor}</span>
                </p>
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
                <div className="h-56 w-full">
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
                          color: "#F1F5F9",
                        }}
                        labelStyle={{ color: "#CBD5E1", fontWeight: 600 }}
                        itemStyle={{ color: "#2DD4BF" }}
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
          </div>
        )}
      </SectionCard>

      {/* 4. AI Prediction & 5. Anomaly Detection */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <SectionCard
          id="prediction"
          title="4. AI Prediction (Internal Pump Leakage)"
          subtitle={
            latestPrediction
              ? `Model ${latestPrediction.model_version} · ${formatDateTime(
                  latestPrediction.prediction_timestamp
                )}`
              : "Supervised multi-class diagnostic output"
          }
          icon={BrainCircuit}
          className="lg:col-span-2"
        >
          {!latestPrediction ? (
            <EmptyState
              title="No AI prediction recorded yet"
              description={
                canRunPrediction
                  ? "Click 'Run Prediction' above to evaluate recent sensor telemetry."
                  : "An administrator or maintenance manager can run ML inference for this asset."
              }
            />
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-navy-950/80 border border-navy-800">
                <div>
                  <p className="text-[11px] text-slate-400">Predicted Condition</p>
                  <div className="flex items-center gap-2 mt-1">
                    <StatusBadge value={latestPrediction.predicted_condition} />
                    <span className="text-xs text-slate-300">
                      (Class {latestPrediction.predicted_leakage_class})
                    </span>
                  </div>
                </div>
                <div>
                  <p className="text-[11px] text-slate-400">Data Validity</p>
                  <div className="mt-1">
                    <StatusBadge value={latestPrediction.data_validity_status} />
                  </div>
                </div>
              </div>

              {/* Class probability bars */}
              <div className="space-y-2.5">
                {[0, 1, 2].map((cls) => {
                  const raw = Number(latestPrediction.class_probabilities?.[String(cls)] || 0);
                  const pct = (raw * 100).toFixed(1);
                  const barCls =
                    cls === 0 ? "bg-emerald-500" : cls === 1 ? "bg-amber-500" : "bg-red-500";
                  return (
                    <div key={cls}>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="text-slate-300">{CLASS_NAMES[cls]}</span>
                        <span className="font-semibold text-slate-100 tabular-nums">{pct}%</span>
                      </div>
                      <div className="h-2 rounded-full bg-navy-950 overflow-hidden">
                        <div className={`h-full ${barCls}`} style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>

              <p className="text-[11px] text-amber-200/80 bg-amber-500/5 border border-amber-500/20 rounded-lg px-3 py-2">
                {latestPrediction.score_disclaimer}
              </p>

              {predictionHistory.length > 1 ? (
                <details className="pt-2 border-t border-navy-800">
                  <summary className="text-xs font-medium text-teal-300 cursor-pointer hover:text-teal-200">
                    Show Prediction Run History ({predictionHistory.length})
                  </summary>
                  <div className="mt-3">
                    <DataTable
                      compact
                      columns={predictionColumns}
                      rows={predictionHistory}
                    />
                  </div>
                </details>
              ) : null}
            </div>
          )}
        </SectionCard>

        <SectionCard
          id="anomaly"
          title="5. Anomaly Detection"
          subtitle="Unsupervised Isolation Forest envelope"
          icon={Radar}
        >
          {!latestPrediction ? (
            <EmptyState
              title="No anomaly score yet"
              description="Run an ML prediction to evaluate telemetry against healthy pump baselines."
            />
          ) : (
            <div className="space-y-4">
              <div className="p-3.5 rounded-xl bg-navy-950/80 border border-navy-800 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-slate-400">Flagged State</span>
                  <StatusBadge
                    value={
                      latestPrediction.anomaly_status?.is_anomaly
                        ? latestPrediction.anomaly_status?.anomaly_type
                        : "NORMAL"
                    }
                  />
                </div>
                <div className="flex items-baseline justify-between">
                  <span className="text-xs text-slate-400">Anomaly Score (0–1)</span>
                  <span className="text-xl font-bold text-slate-100 tabular-nums">
                    {anomalyScore !== null ? anomalyScore.toFixed(4) : "—"}
                  </span>
                </div>
                {anomalyScore !== null ? (
                  <div className="h-2 rounded-full bg-navy-800 overflow-hidden">
                    <div
                      className={`h-full ${
                        latestPrediction.anomaly_status?.is_anomaly
                          ? "bg-orange-400"
                          : "bg-emerald-500"
                      }`}
                      style={{ width: `${Math.min(100, Math.max(0, anomalyScore * 100))}%` }}
                    />
                  </div>
                ) : null}
              </div>

              <ul className="space-y-2 text-xs text-slate-300">
                <li className="flex items-start gap-2">
                  <ShieldAlert className="w-3.5 h-3.5 text-amber-300 shrink-0 mt-0.5" />
                  <span>
                    An anomaly score measures statistical deviation from healthy UCI baseline cycles.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <AlertTriangle className="w-3.5 h-3.5 text-slate-400 shrink-0 mt-0.5" />
                  <span>
                    A flagged anomaly does not automatically confirm equipment failure; compare with
                    leakage class and active threshold alerts.
                  </span>
                </li>
              </ul>
            </div>
          )}
        </SectionCard>
      </div>

      {/* 6. SHAP-Based Explanation */}
      <SectionCard
        id="shap"
        title="6. SHAP-Based Explanation"
        subtitle="Feature contributions shifting model confidence toward or away from the predicted class"
        icon={BrainCircuit}
        action={
          <Link
            to={`/ai-insights?assetId=${asset.id}`}
            className="text-xs text-teal-300 hover:text-teal-200 font-medium"
          >
            Inspect Interactive SHAP Chart →
          </Link>
        }
      >
        {!latestPrediction ? (
          <EmptyState
            title="No SHAP explanation available"
            description="Run an ML prediction to generate feature attribution drivers."
          />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Bullet breakdown */}
            <div className="space-y-3 text-xs">
              {parsedDiagnostic.summary ? (
                <div className="p-3 rounded-lg bg-navy-950/70 border border-navy-800 text-slate-200 font-medium">
                  {parsedDiagnostic.summary}
                </div>
              ) : null}

              {parsedDiagnostic.supporting.length > 0 ? (
                <div className="p-3 rounded-lg bg-emerald-500/5 border border-emerald-500/20 space-y-1.5">
                  <p className="font-semibold text-emerald-300">Supporting Signals (+SHAP)</p>
                  <ul className="list-disc list-inside space-y-1 text-slate-300">
                    {parsedDiagnostic.supporting.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {parsedDiagnostic.opposing.length > 0 ? (
                <div className="p-3 rounded-lg bg-red-500/5 border border-red-500/20 space-y-1.5">
                  <p className="font-semibold text-red-300">Counteracting Signals (-SHAP)</p>
                  <ul className="list-disc list-inside space-y-1 text-slate-300">
                    {parsedDiagnostic.opposing.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {parsedDiagnostic.disclaimer ? (
                <p className="text-[11px] text-slate-400">
                  <strong className="text-slate-300">Disclaimer:</strong>{" "}
                  {parsedDiagnostic.disclaimer}
                </p>
              ) : null}
            </div>

            {/* Visual horizontal attribution bars */}
            <div className="space-y-2.5">
              {shapFeatures.slice(0, 6).map((feat) => {
                const val = Number(feat.shap_contribution) || 0;
                const widthPct = Math.max(6, (Math.abs(val) / maxAbsShap) * 100);
                return (
                  <div
                    key={feat.feature}
                    className="p-2.5 rounded-lg bg-navy-950/70 border border-navy-800 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-slate-200">{feat.feature}</span>
                      <span className="text-[11px] text-slate-400 truncate">
                        val = {Number(feat.value).toFixed(3)}
                      </span>
                      <span
                        className={`font-mono font-semibold tabular-nums ${
                          val >= 0 ? "text-teal-300" : "text-red-400"
                        }`}
                      >
                        {val >= 0 ? "+" : ""}
                        {val.toFixed(3)}
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-navy-800 overflow-hidden">
                      <div
                        className={`h-full ${val >= 0 ? "bg-teal-400" : "bg-red-400"}`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </SectionCard>

      {/* 7. Alert History */}
      <SectionCard
        id="alerts"
        title="7. Alert History"
        subtitle="Threshold breaches, missing configuration notices, and ML detections for this asset"
        icon={Bell}
        badge={
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-navy-800 border border-navy-700 text-slate-300">
            {assetAlerts.length}
          </span>
        }
        action={
          <Link to="/alerts" className="text-xs text-teal-300 hover:text-teal-200 font-medium">
            Open Alerts Queue →
          </Link>
        }
      >
        <DataTable
          compact
          columns={alertColumns}
          rows={assetAlerts}
          loading={false}
          emptyTitle="No alerts recorded for this asset"
          emptyDescription="Threshold breaches and ML anomaly alerts will appear here when triggered."
        />
      </SectionCard>

      {/* 8. Maintenance History */}
      <SectionCard
        id="maintenance"
        title="8. Maintenance History"
        subtitle="Work orders and field repair execution tied to this asset"
        icon={ClipboardList}
        badge={
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-navy-800 border border-navy-700 text-slate-300">
            {assetWorkOrders.length}
          </span>
        }
        action={
          <Link
            to="/work-orders"
            className="text-xs text-teal-300 hover:text-teal-200 font-medium"
          >
            Open Work Orders →
          </Link>
        }
      >
        <DataTable
          compact
          columns={workOrderColumns}
          rows={assetWorkOrders}
          loading={false}
          emptyTitle="No work orders recorded for this asset"
          emptyDescription="Maintenance work orders assigned or completed for this asset will appear here."
          onRowClick={(row) => navigate(`/work-orders/${row.id}`)}
        />
      </SectionCard>
    </div>
  );
}
