import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertOctagon,
  Bell,
  Check,
  CheckCheck,
  ClipboardPlus,
  RefreshCw,
} from "lucide-react";
import { alertsApi, assetsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import StatCard from "../components/ui/StatCard";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRealtimeRefresh } from "../context/RealtimeContext";
import {
  formatDateTime,
  parseAlertDescription,
  recommendedAlertAction,
} from "../utils/diagnostics";

const SEVERITY_WEIGHT = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1 };
const STATUS_WEIGHT = { OPEN: 3, ACKNOWLEDGED: 2, RESOLVED: 1 };

export default function AlertsPage() {
  const { hasRole } = useAuth();
  const canManageAlerts = hasRole("ADMIN", "MAINTENANCE_MANAGER");
  const navigate = useNavigate();

  const [alerts, setAlerts] = useState([]);
  const [assetMap, setAssetMap] = useState({});
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [sortBy, setSortBy] = useState("NEWEST");
  const [loading, setLoading] = useState(true);
  const [updatingId, setUpdatingId] = useState(null);
  const [error, setError] = useState(null);

  const loadAlerts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = {};
      if (statusFilter) params.status = statusFilter;
      if (severityFilter) params.severity = severityFilter;

      const [alertRows, assetRows] = await Promise.all([
        alertsApi.list(params),
        assetsApi.list(),
      ]);
      setAlerts(alertRows);
      setAssetMap(Object.fromEntries(assetRows.map((a) => [a.id, a])));
    } catch (err) {
      setError(err.message || "Failed to load alerts.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, severityFilter]);

  useEffect(() => {
    loadAlerts();
  }, [loadAlerts]);

  useRealtimeRefresh(["alert.created", "alert.updated"], loadAlerts);

  const handleStatusChange = async (alertId, nextStatus) => {
    setUpdatingId(alertId);
    setError(null);
    try {
      await alertsApi.updateStatus(alertId, nextStatus);
      await loadAlerts();
    } catch (err) {
      setError(err.message || "Could not update alert status.");
    } finally {
      setUpdatingId(null);
    }
  };

  const sortedAlerts = useMemo(() => {
    const copy = [...alerts];
    if (sortBy === "SEVERITY") {
      copy.sort(
        (a, b) =>
          (SEVERITY_WEIGHT[b.severity] || 0) - (SEVERITY_WEIGHT[a.severity] || 0) ||
          new Date(b.created_at) - new Date(a.created_at)
      );
    } else if (sortBy === "STATUS") {
      copy.sort(
        (a, b) =>
          (STATUS_WEIGHT[b.status] || 0) - (STATUS_WEIGHT[a.status] || 0) ||
          new Date(b.created_at) - new Date(a.created_at)
      );
    } else {
      copy.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
    }
    return copy;
  }, [alerts, sortBy]);

  const openCount = alerts.filter((a) => a.status === "OPEN").length;
  const criticalCount = alerts.filter(
    (a) => a.severity === "CRITICAL" && a.status !== "RESOLVED"
  ).length;
  const ackCount = alerts.filter((a) => a.status === "ACKNOWLEDGED").length;
  const resolvedCount = alerts.filter((a) => a.status === "RESOLVED").length;

  const columns = [
    {
      key: "severity",
      label: "Severity",
      render: (r) => (
        <div className="space-y-1">
          <StatusBadge value={r.severity} />
          <p className="text-[10px] text-slate-400 tabular-nums whitespace-nowrap">
            {formatDateTime(r.created_at)}
          </p>
        </div>
      ),
    },
    {
      key: "asset_id",
      label: "Asset & Alert Type",
      tdClassName: "whitespace-normal min-w-[140px] max-w-[175px]",
      render: (r) => {
        const asset = assetMap[r.asset_id];
        return (
          <div className="space-y-1">
            <button
              type="button"
              onClick={() => navigate(`/assets/${r.asset_id}`)}
              className="text-left group block"
            >
              <span className="block text-teal-300 group-hover:text-teal-200 font-semibold text-xs">
                {asset ? asset.asset_code : `Asset #${r.asset_id}`}
              </span>
              {asset ? (
                <span className="block text-[11px] text-slate-400 leading-snug">{asset.name}</span>
              ) : null}
            </button>
            <p className="text-[11px] font-mono text-slate-300 break-words">{r.alert_type}</p>
          </div>
        );
      },
    },
    {
      key: "description",
      label: "Detection & Recommended Action",
      tdClassName: "whitespace-normal min-w-[240px] max-w-[360px]",
      render: (r) => {
        const parsed = parseAlertDescription(r.description);
        return (
          <div className="text-xs space-y-1.5">
            <p className="text-slate-100 leading-snug">{parsed.headline}</p>
            {parsed.details.length > 0 || parsed.note ? (
              <details className="text-[11px] text-slate-400">
                <summary className="cursor-pointer text-teal-300/90 hover:text-teal-200 font-medium">
                  View diagnostic breakdown
                </summary>
                <ul className="list-disc list-inside mt-1 space-y-0.5 text-slate-300">
                  {parsed.details.map((d, idx) => (
                    <li key={idx}>{d}</li>
                  ))}
                  {parsed.note ? <li className="text-amber-200/90">Note: {parsed.note}</li> : null}
                </ul>
              </details>
            ) : null}
            <p className="text-[11px] text-sky-300 bg-sky-500/10 border border-sky-500/20 rounded px-2 py-0.5 inline-block">
              Action: {recommendedAlertAction(r)}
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

  if (canManageAlerts) {
    columns.push({
      key: "actions",
      label: "Actions",
      tdClassName: "whitespace-normal min-w-[180px]",
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          {r.status === "OPEN" ? (
            <button
              type="button"
              disabled={updatingId === r.id}
              onClick={() => handleStatusChange(r.id, "ACKNOWLEDGED")}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/30 text-sky-200 text-xs whitespace-nowrap disabled:opacity-50"
            >
              <Check className="w-3 h-3" />
              <span>Acknowledge</span>
            </button>
          ) : null}
          {r.status !== "RESOLVED" ? (
            <>
              <button
                type="button"
                disabled={updatingId === r.id}
                onClick={() => handleStatusChange(r.id, "RESOLVED")}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-200 text-xs whitespace-nowrap disabled:opacity-50"
              >
                <CheckCheck className="w-3 h-3" />
                <span>Resolve</span>
              </button>
              <button
                type="button"
                onClick={() =>
                  navigate(`/work-orders?create=1&alert_id=${r.id}&asset_id=${r.asset_id}`)
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-teal-500/15 hover:bg-teal-500/25 border border-teal-500/30 text-teal-200 text-xs whitespace-nowrap"
              >
                <ClipboardPlus className="w-3 h-3" />
                <span>Work Order</span>
              </button>
            </>
          ) : (
            <span className="text-xs text-slate-500">Closed</span>
          )}
        </div>
      ),
    });
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Maintenance & Anomaly Alerts</h2>
          <p className="text-xs text-slate-400">
            Triage active threshold breaches, missing-configuration alerts, and ML detections.
          </p>
        </div>

        <button
          type="button"
          onClick={loadAlerts}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard
          label="Open Alerts"
          value={loading ? "—" : openCount}
          helper="Awaiting triage"
          icon={Bell}
          tone={openCount > 0 ? "warning" : "default"}
        />
        <StatCard
          label="Active Critical"
          value={loading ? "—" : criticalCount}
          helper="Immediate attention"
          icon={AlertOctagon}
          tone={criticalCount > 0 ? "critical" : "default"}
        />
        <StatCard
          label="Acknowledged"
          value={loading ? "—" : ackCount}
          helper="Under review or dispatch"
          icon={Check}
          tone="info"
        />
        <StatCard
          label="Resolved"
          value={loading ? "—" : resolvedCount}
          helper="Closed alert history"
          icon={CheckCheck}
          tone="healthy"
        />
      </div>

      {/* Filters & Sorting */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 bg-navy-900 border border-navy-700 rounded-xl p-4">
        <div>
          <label className="block text-[11px] font-medium text-slate-400 mb-1">Status</label>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
          >
            <option value="">All Statuses</option>
            <option value="OPEN">OPEN</option>
            <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
            <option value="RESOLVED">RESOLVED</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-medium text-slate-400 mb-1">Severity</label>
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
          >
            <option value="">All Severities</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-medium text-slate-400 mb-1">Sort By</label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
          >
            <option value="NEWEST">Newest First</option>
            <option value="SEVERITY">Highest Severity</option>
            <option value="STATUS">Open Priority First</option>
          </select>
        </div>
      </div>

      <DataTable
        compact
        columns={columns}
        rows={sortedAlerts}
        loading={loading}
        error={error}
        onRetry={loadAlerts}
        emptyTitle="No alerts found"
        emptyDescription="No alerts match the selected status or severity filter."
      />
    </div>
  );
}
