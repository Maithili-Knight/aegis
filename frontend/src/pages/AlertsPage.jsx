import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Check, CheckCheck, RefreshCw } from "lucide-react";
import { alertsApi, assetsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

export default function AlertsPage() {
  const { hasRole } = useAuth();
  const canManageAlerts = hasRole("ADMIN", "MAINTENANCE_MANAGER");
  const navigate = useNavigate();

  const [alerts, setAlerts] = useState([]);
  const [assetMap, setAssetMap] = useState({});
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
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

  const columns = [
    {
      key: "created_at",
      label: "Timestamp (UTC)",
      render: (r) => (
        <span className="text-xs text-slate-300 tabular-nums">
          {r.created_at ? new Date(r.created_at).toLocaleString() : "—"}
        </span>
      ),
    },
    {
      key: "asset_id",
      label: "Asset",
      render: (r) => {
        const asset = assetMap[r.asset_id];
        return (
          <button
            type="button"
            onClick={() => navigate(`/assets/${r.asset_id}`)}
            className="text-left text-teal-300 hover:text-teal-200 font-medium text-xs"
          >
            {asset ? `${asset.asset_code} — ${asset.name}` : `Asset #${r.asset_id}`}
          </button>
        );
      },
    },
    { key: "alert_type", label: "Type" },
    {
      key: "severity",
      label: "Severity",
      render: (r) => <StatusBadge value={r.severity} />,
    },
    {
      key: "status",
      label: "Status",
      render: (r) => <StatusBadge value={r.status} />,
    },
    {
      key: "description",
      label: "Description",
      render: (r) => <span className="whitespace-normal text-xs max-w-md block">{r.description}</span>,
    },
  ];

  if (canManageAlerts) {
    columns.push({
      key: "actions",
      label: "Actions",
      render: (r) => (
        <div className="flex items-center gap-1.5">
          {r.status === "OPEN" ? (
            <button
              type="button"
              disabled={updatingId === r.id}
              onClick={() => handleStatusChange(r.id, "ACKNOWLEDGED")}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/30 text-sky-200 text-xs disabled:opacity-50"
            >
              <Check className="w-3 h-3" />
              <span>Acknowledge</span>
            </button>
          ) : null}
          {r.status !== "RESOLVED" ? (
            <button
              type="button"
              disabled={updatingId === r.id}
              onClick={() => handleStatusChange(r.id, "RESOLVED")}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-200 text-xs disabled:opacity-50"
            >
              <CheckCheck className="w-3 h-3" />
              <span>Resolve</span>
            </button>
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
            Live threshold-breach and ML-generated alerts with duplicate suppression.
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

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3.5 py-2 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100"
        >
          <option value="">All Statuses</option>
          <option value="OPEN">OPEN</option>
          <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
          <option value="RESOLVED">RESOLVED</option>
        </select>
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="px-3.5 py-2 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100"
        >
          <option value="">All Severities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>
      </div>

      <DataTable
        columns={columns}
        rows={alerts}
        loading={loading}
        error={error}
        onRetry={loadAlerts}
        emptyTitle="No alerts found"
        emptyDescription="No alerts match the selected status or severity filter."
      />
    </div>
  );
}
