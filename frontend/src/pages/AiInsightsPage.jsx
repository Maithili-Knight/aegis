import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  BrainCircuit,
  Gauge,
  Play,
  Radar,
  RefreshCw,
  Scale,
  ShieldCheck,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { assetsApi, predictionsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import SectionCard from "../components/ui/SectionCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRealtimeRefresh } from "../context/RealtimeContext";
import { formatDateTime, parseDiagnosticBullets } from "../utils/diagnostics";

const CLASS_LABELS = {
  "0": "Class 0 — No Leakage",
  "1": "Class 1 — Weak Leakage",
  "2": "Class 2 — Severe Leakage",
};

export default function AiInsightsPage() {
  const { hasRole } = useAuth();
  const canRunPrediction = hasRole("ADMIN", "MAINTENANCE_MANAGER");
  const [searchParams, setSearchParams] = useSearchParams();

  const [assets, setAssets] = useState([]);
  const [prioritizedMap, setPrioritizedMap] = useState({});
  const [selectedAssetId, setSelectedAssetId] = useState(searchParams.get("assetId") || "");
  const [latestPred, setLatestPred] = useState(null);
  const [explanation, setExplanation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [noPredictionYet, setNoPredictionYet] = useState(false);
  const [actionNotice, setActionNotice] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    Promise.all([assetsApi.list(), assetsApi.prioritized().catch(() => ({ assets: [] }))])
      .then(([list, prioData]) => {
        setAssets(list);
        const pMap = Object.fromEntries(
          (prioData.assets || []).map((row) => [String(row.asset.id), row])
        );
        setPrioritizedMap(pMap);
        setSelectedAssetId((prev) => prev || (list.length > 0 ? String(list[0].id) : ""));
        if (list.length === 0) {
          setLoading(false);
        }
      })
      .catch((err) => {
        setError(err.message || "Failed to load assets.");
        setLoading(false);
      });
  }, []);

  const loadInsights = useCallback(async () => {
    if (!selectedAssetId) return;
    setLoading(true);
    setError(null);
    setNoPredictionYet(false);
    setActionNotice(null);
    try {
      const [predData, explData, prioData] = await Promise.all([
        predictionsApi.getLatest(selectedAssetId),
        predictionsApi.getExplanation(selectedAssetId),
        assetsApi.prioritized().catch(() => ({ assets: [] })),
      ]);
      setLatestPred(predData);
      setExplanation(explData);
      if (prioData?.assets?.length) {
        setPrioritizedMap(
          Object.fromEntries(prioData.assets.map((row) => [String(row.asset.id), row]))
        );
      }
    } catch (err) {
      if (err.status === 404 && err.code === "PREDICTION_NOT_FOUND") {
        setLatestPred(null);
        setExplanation(null);
        setNoPredictionYet(true);
      } else {
        setError(err.message || "Failed to load AI prediction insights.");
      }
    } finally {
      setLoading(false);
    }
  }, [selectedAssetId]);

  useEffect(() => {
    loadInsights();
  }, [loadInsights]);

  useRealtimeRefresh(["prediction.generated", "model.promoted", "model.rolled_back"], (ev) => {
    if (
      ev.type === "model.promoted" ||
      ev.type === "model.rolled_back" ||
      Number(ev?.data?.asset_id) === Number(selectedAssetId)
    ) {
      loadInsights();
    }
  });

  const handleRun = async (allowStale = false) => {
    if (!selectedAssetId) return;
    setRunning(true);
    setActionNotice(null);
    try {
      await predictionsApi.run(selectedAssetId, allowStale ? { allow_stale: true } : {});
      await loadInsights();
    } catch (err) {
      setActionNotice({
        code: err.code,
        message: err.message || "Prediction could not be executed.",
        isStale: err.code === "STALE_SENSOR_DATA",
      });
    } finally {
      setRunning(false);
    }
  };

  const shapChartData = useMemo(() => {
    const features = explanation?.top_contributing_features || [];
    return [...features]
      .reverse()
      .map((f) => ({
        feature: f.feature,
        shap: Number(f.shap_contribution),
        value: f.value,
      }));
  }, [explanation]);

  const featureColumns = [
    {
      key: "feature",
      label: "Feature",
      render: (r) => <span className="font-mono font-semibold text-slate-100">{r.feature}</span>,
    },
    {
      key: "physical_quantity",
      label: "Physical Quantity",
      tdClassName: "whitespace-normal min-w-[180px] text-xs text-slate-300",
    },
    {
      key: "value",
      label: "Observed Value",
      render: (r) => <span className="tabular-nums">{Number(r.value).toFixed(3)}</span>,
    },
    {
      key: "shap_contribution",
      label: "SHAP (Log-Odds)",
      render: (r) => (
        <span
          className={`tabular-nums font-semibold ${
            r.shap_contribution >= 0 ? "text-teal-300" : "text-red-400"
          }`}
        >
          {r.shap_contribution >= 0 ? "+" : ""}
          {Number(r.shap_contribution).toFixed(4)}
        </span>
      ),
    },
    {
      key: "direction",
      label: "Impact Direction",
      render: (r) => (
        <span
          className={`text-xs font-medium ${
            r.direction === "positive" ? "text-teal-300" : "text-red-300"
          }`}
        >
          {r.direction === "positive" ? "Supports predicted class" : "Opposes predicted class"}
        </span>
      ),
    },
  ];

  const prioEntry = prioritizedMap[String(selectedAssetId)] || null;
  const parsedDiagnostic = parseDiagnosticBullets(explanation?.explanation);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            Explainable AI Diagnostics (SHAP)
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Inspect supervised leakage outputs, Isolation Forest anomaly scoring, and transparent
            business risk separation.
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {canRunPrediction && selectedAssetId ? (
            <button
              type="button"
              disabled={running}
              onClick={() => handleRun(false)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-60"
            >
              <Play className="w-3.5 h-3.5" />
              <span>{running ? "Running..." : "Run Prediction"}</span>
            </button>
          ) : null}
          <button
            type="button"
            onClick={loadInsights}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="flex-1 max-w-md">
          <select
            value={selectedAssetId}
            onChange={(e) => {
              setSelectedAssetId(e.target.value);
              setSearchParams(e.target.value ? { assetId: e.target.value } : {});
            }}
            className="w-full px-3.5 py-2.5 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100"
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
        </div>
        {selectedAssetId ? (
          <Link
            to={`/assets/${selectedAssetId}`}
            className="text-xs text-teal-300 hover:text-teal-200 font-medium"
          >
            Open Full Asset Profile →
          </Link>
        ) : null}
      </div>

      {actionNotice ? (
        <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="text-xs text-amber-100">
            <p className="font-semibold">{actionNotice.code || "Inference Notice"}</p>
            <p className="mt-0.5 text-amber-200/80">{actionNotice.message}</p>
          </div>
          {actionNotice.isStale && canRunPrediction ? (
            <button
              type="button"
              onClick={() => handleRun(true)}
              className="px-3 py-1.5 rounded-lg bg-amber-500/20 border border-amber-400/40 text-xs font-medium text-amber-100 hover:bg-amber-500/30"
            >
              Run Anyway (Flag Stale)
            </button>
          ) : null}
        </div>
      ) : null}

      {error ? <ErrorState message={error} onRetry={loadInsights} /> : null}

      {loading ? (
        <LoadingState message="Loading prediction and SHAP feature attributions..." />
      ) : noPredictionYet ? (
        <EmptyState
          title="No prediction recorded for this asset"
          description={
            canRunPrediction
              ? "Click 'Run Prediction' above to generate ML leakage classification and SHAP explanations."
              : "Ask an administrator or maintenance manager to run ML inference for this asset."
          }
        />
      ) : latestPred && explanation ? (
        <div className="space-y-6">
          {/* Separated Core Metric Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between text-slate-400">
                <span className="text-[11px] font-semibold uppercase tracking-wider">
                  Prediction Class
                </span>
                <BrainCircuit className="w-4 h-4 text-teal-400" />
              </div>
              <p className="text-lg font-bold text-slate-100">
                Class {latestPred.predicted_leakage_class}
              </p>
              <StatusBadge value={latestPred.predicted_condition} />
            </div>

            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between text-slate-400">
                <span className="text-[11px] font-semibold uppercase tracking-wider">
                  Heuristic Health Index
                </span>
                <Gauge className="w-4 h-4 text-teal-400" />
              </div>
              <p className="text-2xl font-bold text-teal-300 tabular-nums">
                {latestPred.derived_health_score}{" "}
                <span className="text-xs font-normal text-slate-400">/ 100</span>
              </p>
              <div className="h-1.5 rounded-full bg-navy-950 overflow-hidden">
                <div
                  className="h-full bg-teal-400"
                  style={{
                    width: `${Math.min(100, Math.max(0, Number(latestPred.derived_health_score) || 0))}%`,
                  }}
                />
              </div>
            </div>

            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between text-slate-400">
                <span className="text-[11px] font-semibold uppercase tracking-wider">
                  Anomaly Score
                </span>
                <Radar className="w-4 h-4 text-orange-400" />
              </div>
              <p className="text-2xl font-bold text-slate-100 tabular-nums">
                {Number(latestPred.anomaly_status?.anomaly_score || 0).toFixed(4)}
              </p>
              <StatusBadge
                value={
                  latestPred.anomaly_status?.is_anomaly
                    ? latestPred.anomaly_status?.anomaly_type
                    : "NORMAL"
                }
              />
            </div>

            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between text-slate-400">
                <span className="text-[11px] font-semibold uppercase tracking-wider">
                  Model & Data Validity
                </span>
                <ShieldCheck className="w-4 h-4 text-teal-400" />
              </div>
              <p className="text-sm font-semibold text-slate-100 font-mono">
                {latestPred.model_version}
              </p>
              <div className="flex items-center justify-between gap-2">
                <StatusBadge value={latestPred.data_validity_status} />
                <span className="text-[10px] text-slate-400 tabular-nums">
                  {formatDateTime(latestPred.prediction_timestamp)}
                </span>
              </div>
            </div>
          </div>

          {/* Model Output vs Business Risk Score Separation Card */}
          <SectionCard
            title="Model Probabilities vs. Business Risk Prioritization"
            subtitle="ML outputs measure dataset pattern confidence; business risk incorporates criticality, anomalies & alert/WO history"
            icon={Scale}
          >
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              {/* Left: Model Confidence Distribution */}
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold tracking-wide text-slate-200">
                    Model Confidence Distribution
                  </h4>
                  <span className="text-[10px] px-2 py-0.5 rounded bg-navy-800 border border-navy-700 text-amber-300">
                    UN_CALIBRATED_ML_MODEL_OUTPUTS
                  </span>
                </div>

                <div className="space-y-3">
                  {["0", "1", "2"].map((clsKey) => {
                    const prob = Number(explanation.class_probabilities?.[clsKey] || 0);
                    const pct = (prob * 100).toFixed(1);
                    const barColor =
                      clsKey === "0"
                        ? "bg-emerald-500"
                        : clsKey === "1"
                        ? "bg-amber-500"
                        : "bg-red-500";
                    return (
                      <div key={clsKey}>
                        <div className="flex justify-between text-xs mb-1">
                          <span className="text-slate-300">{CLASS_LABELS[clsKey]}</span>
                          <span className="font-semibold text-slate-100 tabular-nums">{pct}%</span>
                        </div>
                        <div className="w-full h-2 rounded-full bg-navy-950 overflow-hidden">
                          <div className={`h-full ${barColor}`} style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>

                <div className="p-3 rounded-lg bg-amber-500/5 border border-amber-500/20 flex items-start gap-2 text-[11px] text-amber-200/90">
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-300 shrink-0 mt-0.5" />
                  <span>{explanation.score_disclaimer}</span>
                </div>
              </div>

              {/* Right: Business Risk Breakdown */}
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Business Risk Score
                  </h4>
                  <span className="text-[10px] px-2 py-0.5 rounded bg-navy-800 border border-navy-700 text-teal-300">
                    BUSINESS_RISK_INDEX_0_100
                  </span>
                </div>

                {prioEntry ? (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between p-3.5 rounded-xl bg-navy-950/80 border border-navy-800">
                      <div>
                        <p className="text-xs text-slate-400">
                          Fleet Rank #{prioEntry.priority_rank}
                        </p>
                        <p className="text-2xl font-bold text-slate-100 tabular-nums mt-0.5">
                          {prioEntry.business_risk_score}{" "}
                          <span className="text-xs text-slate-400 font-normal">/ 100</span>
                        </p>
                      </div>
                      <StatusBadge value={prioEntry.priority_tier} />
                    </div>

                    <div className="grid grid-cols-2 gap-2.5 text-xs">
                      <div className="p-2.5 rounded-lg bg-navy-950/60 border border-navy-800">
                        <span className="text-slate-400">Condition Component</span>
                        <p className="font-semibold text-slate-100 tabular-nums mt-0.5">
                          {prioEntry.risk_breakdown.condition_risk} / 45
                        </p>
                      </div>
                      <div className="p-2.5 rounded-lg bg-navy-950/60 border border-navy-800">
                        <span className="text-slate-400">Anomaly Component</span>
                        <p className="font-semibold text-slate-100 tabular-nums mt-0.5">
                          {prioEntry.risk_breakdown.anomaly_risk} / 20
                        </p>
                      </div>
                      <div className="p-2.5 rounded-lg bg-navy-950/60 border border-navy-800">
                        <span className="text-slate-400">Asset Criticality</span>
                        <p className="font-semibold text-slate-100 tabular-nums mt-0.5">
                          {prioEntry.risk_breakdown.criticality_risk} / 20
                        </p>
                      </div>
                      <div className="p-2.5 rounded-lg bg-navy-950/60 border border-navy-800">
                        <span className="text-slate-400">Maintenance History</span>
                        <p className="font-semibold text-slate-100 tabular-nums mt-0.5">
                          {prioEntry.risk_breakdown.maintenance_history_risk} / 15
                        </p>
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">Business risk breakdown unavailable.</p>
                )}
              </div>
            </div>
          </SectionCard>

          {/* SHAP Visual Chart + Bullet Diagnostic Summary */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <SectionCard
              title="Diagnostic Breakdown"
              subtitle="Structured feature attribution summary"
              className="lg:col-span-1"
            >
              <div className="space-y-3 text-xs">
                {parsedDiagnostic.summary ? (
                  <p className="p-3 rounded-lg bg-navy-950/80 border border-navy-800 text-slate-100 font-medium">
                    {parsedDiagnostic.summary}
                  </p>
                ) : null}

                {parsedDiagnostic.supporting.length > 0 ? (
                  <div className="p-3 rounded-lg bg-emerald-500/5 border border-emerald-500/20 space-y-1.5">
                    <p className="font-semibold text-emerald-300">Supporting Signals</p>
                    <ul className="list-disc list-inside space-y-1 text-slate-300">
                      {parsedDiagnostic.supporting.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {parsedDiagnostic.opposing.length > 0 ? (
                  <div className="p-3 rounded-lg bg-red-500/5 border border-red-500/20 space-y-1.5">
                    <p className="font-semibold text-red-300">Counteracting Signals</p>
                    <ul className="list-disc list-inside space-y-1 text-slate-300">
                      {parsedDiagnostic.opposing.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {parsedDiagnostic.disclaimer ? (
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    <strong className="text-slate-300">Causality Notice:</strong>{" "}
                    {parsedDiagnostic.disclaimer}
                  </p>
                ) : null}
              </div>
            </SectionCard>

            <SectionCard
              title="SHAP Top Feature Contributions (Log-Odds)"
              subtitle="Teal bars support the predicted class · Red bars oppose it"
              className="lg:col-span-2"
            >
              <div className="h-80 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={shapChartData}
                    layout="vertical"
                    margin={{ top: 5, right: 20, left: 40, bottom: 5 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1A2642" />
                    <XAxis type="number" stroke="#94A3B8" fontSize={11} />
                    <YAxis
                      type="category"
                      dataKey="feature"
                      stroke="#94A3B8"
                      fontSize={11}
                      width={95}
                    />
                    <ReferenceLine x={0} stroke="#64748B" />
                    <Tooltip
                      cursor={{ fill: "rgba(30, 41, 59, 0.45)" }}
                      content={({ active, payload }) => {
                        if (!active || !payload?.length) return null;
                        const item = payload[0].payload;
                        const shapNum = Number(item.shap);
                        const isPositive = shapNum >= 0;
                        return (
                          <div className="bg-navy-950 border border-navy-600 rounded-lg px-3 py-2 text-xs shadow-lg space-y-1">
                            <p className="font-mono font-semibold text-slate-100">{item.feature}</p>
                            <p className="text-slate-300 tabular-nums">
                              SHAP:{" "}
                              <span
                                className={`font-semibold ${
                                  isPositive ? "text-teal-300" : "text-red-400"
                                }`}
                              >
                                {isPositive ? "+" : ""}
                                {shapNum.toFixed(6)}
                              </span>
                            </p>
                            {item.value !== undefined && item.value !== null ? (
                              <p className="text-slate-400 tabular-nums">
                                Feature value:{" "}
                                <span className="text-slate-200">{Number(item.value).toFixed(4)}</span>
                              </p>
                            ) : null}
                          </div>
                        );
                      }}
                    />
                    <Bar dataKey="shap">
                      {shapChartData.map((entry, idx) => (
                        <Cell
                          key={`cell-${idx}`}
                          fill={entry.shap >= 0 ? "#14B8A6" : "#EF4444"}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </SectionCard>
          </div>

          {/* Top contributing sensors table */}
          <SectionCard
            title="Top Contributing Sensor Features"
            subtitle="Exact feature values and log-odds SHAP weights returned by TreeExplainer"
          >
            <DataTable
              compact
              columns={featureColumns}
              rows={explanation.top_contributing_features || []}
              keyField="feature"
            />
          </SectionCard>
        </div>
      ) : null}
    </div>
  );
}
