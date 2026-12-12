import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Activity, AlertTriangle, Bell, CheckCircle2, Cpu, RefreshCw } from "lucide-react";
import { alertsApi, assetsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import StatCard from "../components/ui/StatCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";

export default function DashboardPage() {
  const navigate = useNavigate();
  const [prioritized, setPrioritized] = useState([]);
  const [openAlerts, setOpenAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [prioData, alertsData] = await Promise.all([
        assetsApi.prioritized(),
        alertsApi.list({ status: "OPEN", limit: 10 }),
      ]);
      setPrioritized(prioData.assets || []);
      setOpenAlerts(alertsData || []);
    } catch (err) {
      setError(err.message || "Failed to load dashboard intelligence.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const assetMap = Object.fromEntries(prioritized.map((item) => [item.asset.id, item.asset]));

  const operationalCount = prioritized.filter((p) => p.asset.status === "OPERATIONAL").length;
  const criticalPriorityCount = prioritized.filter(
    (p) => p.priority_tier === "CRITICAL" || p.priority_tier === "HIGH"
  ).length;

  const conditionCounts = prioritized.reduce(
    (acc, item) => {
      const cond = item.latest_prediction?.predicted_condition || "UNSCORED";
      acc[cond] = (acc[cond] || 0) + 1;
      return acc;
    },
    { NO_LEAKAGE: 0, WEAK_LEAKAGE: 0, SEVERE_LEAKAGE: 0, UNSCORED: 0 }
  );

  const predictionSummaries = prioritized
    .filter((item) => item.latest_prediction !== null)
    .slice(0, 5);

  const priorityColumns = [
    {
      key: "priority_rank",
      label: "Rank",
      render: (row) => <span className="font-semibold tabular-nums">#{row.priority_rank}</span>,
    },
    {
      key: "asset_code",
      label: "Asset",
      render: (row) => (
        <div>
          <p className="font-medium text-slate-100">{row.asset.asset_code}</p>
          <p className="text-xs text-slate-400">{row.asset.name}</p>
        </div>
      ),
    },
    {
      key: "risk_score",
      label: "Risk Score",
      render: (row) => (
        <div className="flex items-center gap-2">
          <span className="font-semibold tabular-nums">{row.risk_score}</span>
          <StatusBadge value={row.priority_tier} />
        </div>
      ),
    },
    {
      key: "predicted_condition",
      label: "Predicted Condition",
      render: (row) =>
        row.latest_prediction ? (
          <StatusBadge value={row.latest_prediction.predicted_condition} />
        ) : (
          <span className="text-xs text-slate-500">Not scored</span>
        ),
    },
    {
      key: "health_score",
      label: "Health Index",
      render: (row) =>
        row.latest_prediction ? (
          <span className="tabular-nums text-teal-300 font-medium">
            {row.latest_prediction.derived_health_score}/100
          </span>
        ) : (
          <span className="text-xs text-slate-500">—</span>
        ),
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Fleet Predictive Intelligence</h2>
          <p className="text-xs text-slate-400">
            Live fleet reliability, ML leakage diagnostics, anomaly alerts, and risk prioritization.
          </p>
        </div>
        <button
          type="button"
          onClick={loadDashboard}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {error ? <ErrorState message={error} onRetry={loadDashboard} /> : null}

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <StatCard
          label="Registered Assets"
          value={loading ? "—" : prioritized.length}
          helper="Total monitored pumps & units"
          icon={Cpu}
        />
        <StatCard
          label="Operational Status"
          value={loading ? "—" : operationalCount}
          helper="Assets currently operational"
          icon={CheckCircle2}
          tone="healthy"
        />
        <StatCard
          label="High / Critical Risk"
          value={loading ? "—" : criticalPriorityCount}
          helper="Priority score >= 50"
          icon={AlertTriangle}
          tone="critical"
        />
        <StatCard
          label="Open Alerts"
          value={loading ? "—" : openAlerts.length}
          helper="Threshold & ML active alerts"
          icon={Bell}
          tone={openAlerts.length > 0 ? "warning" : "default"}
        />
      </div>

      {/* Component Condition Counts */}
      <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-200">
            Predicted Pump Leakage Distribution
          </h3>
          <button
            type="button"
            onClick={() => navigate("/ai-insights")}
            className="text-xs text-teal-300 hover:text-teal-200"
          >
            Open AI Insights
          </button>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
          <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20">
            <p className="text-xs text-emerald-300">No Leakage</p>
            <p className="text-xl font-bold text-slate-100 mt-1 tabular-nums">
              {loading ? "—" : conditionCounts.NO_LEAKAGE}
            </p>
          </div>
          <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/20">
            <p className="text-xs text-amber-300">Weak Leakage</p>
            <p className="text-xl font-bold text-slate-100 mt-1 tabular-nums">
              {loading ? "—" : conditionCounts.WEAK_LEAKAGE}
            </p>
          </div>
          <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/20">
            <p className="text-xs text-red-300">Severe Leakage</p>
            <p className="text-xl font-bold text-slate-100 mt-1 tabular-nums">
              {loading ? "—" : conditionCounts.SEVERE_LEAKAGE}
            </p>
          </div>
          <div className="p-3 rounded-lg bg-navy-800 border border-navy-700">
            <p className="text-xs text-slate-400">Unscored</p>
            <p className="text-xl font-bold text-slate-100 mt-1 tabular-nums">
              {loading ? "—" : conditionCounts.UNSCORED}
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* High-Priority Assets */}
        <div className="lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">High-Priority Assets</h3>
            <button
              type="button"
              onClick={() => navigate("/prioritization")}
              className="text-xs text-teal-300 hover:text-teal-200"
            >
              View ranking breakdown
            </button>
          </div>
          <DataTable
            columns={priorityColumns}
            rows={prioritized.slice(0, 6)}
            keyField="priority_rank"
            loading={loading}
            error={null}
            emptyTitle="No registered assets"
            onRowClick={(row) => navigate(`/assets/${row.asset.id}`)}
          />
        </div>

        {/* Active Alerts + Latest Predictions */}
        <div className="space-y-6">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-200">Active Open Alerts</h3>
              <button
                type="button"
                onClick={() => navigate("/alerts")}
                className="text-xs text-teal-300 hover:text-teal-200"
              >
                Manage alerts
              </button>
            </div>
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
              {loading ? (
                <LoadingState message="Loading active alerts..." />
              ) : openAlerts.length === 0 ? (
                <EmptyState
                  title="No active open alerts"
                  description="All threshold and ML alerts are resolved or none have fired."
                />
              ) : (
                <div className="divide-y divide-navy-800">
                  {openAlerts.slice(0, 5).map((al) => (
                    <button
                      key={al.id}
                      type="button"
                      onClick={() => navigate(`/assets/${al.asset_id}`)}
                      className="w-full text-left py-2.5 hover:bg-navy-800/40 rounded px-1 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-200">
                          {assetMap[al.asset_id]?.asset_code || `Asset #${al.asset_id}`} ·{" "}
                          {al.alert_type}
                        </span>
                        <StatusBadge value={al.severity} />
                      </div>
                      <p className="text-xs text-slate-400 mt-1 line-clamp-2">{al.description}</p>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-200">Latest Predictions</h3>
              <Activity className="w-4 h-4 text-teal-400" />
            </div>
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
              {loading ? (
                <LoadingState message="Loading predictions..." />
              ) : predictionSummaries.length === 0 ? (
                <EmptyState
                  title="No predictions persisted yet"
                  description="Open an asset or AI Insights to run ML inference on telemetry."
                />
              ) : (
                <div className="divide-y divide-navy-800">
                  {predictionSummaries.map((item) => (
                    <button
                      key={item.asset.id}
                      type="button"
                      onClick={() => navigate(`/assets/${item.asset.id}`)}
                      className="w-full text-left py-2.5 hover:bg-navy-800/40 rounded px-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-200">
                          {item.asset.asset_code}
                        </span>
                        <StatusBadge value={item.latest_prediction.predicted_condition} />
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-slate-400 mt-1">
                        <span>
                          Health: {item.latest_prediction.derived_health_score}/100 ·{" "}
                          {item.latest_prediction.anomaly_status?.is_anomaly
                            ? "Anomaly Flagged"
                            : "Normal Envelope"}
                        </span>
                        <span>{item.latest_prediction.model_version}</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
