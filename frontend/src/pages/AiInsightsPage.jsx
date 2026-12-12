import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Play, RefreshCw } from "lucide-react";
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
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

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
  const [selectedAssetId, setSelectedAssetId] = useState(searchParams.get("assetId") || "");
  const [latestPred, setLatestPred] = useState(null);
  const [explanation, setExplanation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [noPredictionYet, setNoPredictionYet] = useState(false);
  const [actionNotice, setActionNotice] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    assetsApi
      .list()
      .then((list) => {
        setAssets(list);
        if (!selectedAssetId && list.length > 0) {
          setSelectedAssetId(String(list[0].id));
        } else if (list.length === 0) {
          setLoading(false);
        }
      })
      .catch((err) => {
        setError(err.message || "Failed to load assets.");
        setLoading(false);
      });
  }, [selectedAssetId]);

  const loadInsights = useCallback(async () => {
    if (!selectedAssetId) return;
    setLoading(true);
    setError(null);
    setNoPredictionYet(false);
    setActionNotice(null);
    try {
      const [predData, explData] = await Promise.all([
        predictionsApi.getLatest(selectedAssetId),
        predictionsApi.getExplanation(selectedAssetId),
      ]);
      setLatestPred(predData);
      setExplanation(explData);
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
    { key: "feature", label: "Feature" },
    { key: "physical_quantity", label: "Physical Quantity" },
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
          className={`tabular-nums font-medium ${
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
      label: "Direction",
      render: (r) => (
        <span
          className={`text-xs font-medium ${
            r.direction === "positive" ? "text-teal-300" : "text-red-300"
          }`}
        >
          {r.direction === "positive" ? "Supports class" : "Opposes class"}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            Explainable AI Diagnostics (SHAP)
          </h2>
          <p className="text-xs text-slate-400">
            Inspect model confidence scores, SHAP sensor contributions, and anomaly flags.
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

      <div className="max-w-md">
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
          {/* Summary cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
              <p className="text-xs text-slate-400">Predicted Leakage Class</p>
              <p className="text-lg font-semibold text-slate-100 mt-1">
                Class {latestPred.predicted_leakage_class}
              </p>
              <div className="mt-2">
                <StatusBadge value={latestPred.predicted_condition} />
              </div>
            </div>

            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
              <p className="text-xs text-slate-400">Derived Health Index</p>
              <p className="text-2xl font-bold text-teal-300 mt-1 tabular-nums">
                {latestPred.derived_health_score}{" "}
                <span className="text-xs font-normal text-slate-400">/ 100</span>
              </p>
              <p className="text-[11px] text-slate-500 mt-1">Heuristic index (not calibrated)</p>
            </div>

            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
              <p className="text-xs text-slate-400">Anomaly Status</p>
              <div className="mt-2">
                <StatusBadge
                  value={
                    latestPred.anomaly_status?.is_anomaly
                      ? latestPred.anomaly_status?.anomaly_type
                      : "NORMAL"
                  }
                />
              </div>
              <p className="text-xs text-slate-400 mt-2 tabular-nums">
                Score: {latestPred.anomaly_status?.anomaly_score}
              </p>
            </div>

            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
              <p className="text-xs text-slate-400">Model & Validity</p>
              <p className="text-sm font-semibold text-slate-100 mt-1">
                {latestPred.model_version}
              </p>
              <div className="mt-2">
                <StatusBadge value={latestPred.data_validity_status} />
              </div>
            </div>
          </div>

          {/* Model Confidence + SHAP Chart */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-slate-200">
                  Model Confidence Distribution
                </h3>
                <p className="text-[11px] text-slate-400 mt-1">
                  {explanation.score_disclaimer}
                </p>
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

              <div className="p-3.5 rounded-lg bg-navy-950 border border-navy-800 text-xs text-slate-300 leading-relaxed">
                <p className="font-semibold text-slate-200 mb-1">Diagnostic Explanation</p>
                <p>{explanation.explanation}</p>
              </div>
            </div>

            <div className="lg:col-span-2 bg-navy-900 border border-navy-700 rounded-xl p-5">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-sm font-semibold text-slate-200">
                  SHAP Top Feature Contributions (Log-Odds)
                </h3>
                <span className="text-xs text-slate-400">
                  Teal = supports class · Red = opposes class
                </span>
              </div>
              <div className="h-72 w-full">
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
                      width={90}
                    />
                    <ReferenceLine x={0} stroke="#64748B" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0B1120",
                        borderColor: "#243456",
                        borderRadius: "8px",
                        fontSize: "12px",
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
            </div>
          </div>

          {/* Top contributing sensors table */}
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-200">Top Contributing Sensor Features</h3>
            <DataTable
              columns={featureColumns}
              rows={explanation.top_contributing_features || []}
              keyField="feature"
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
