import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Info, RefreshCw } from "lucide-react";
import { assetsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import StatusBadge from "../components/ui/StatusBadge";

export default function PrioritizationPage() {
  const navigate = useNavigate();
  const [formula, setFormula] = useState("");
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadPrioritized = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await assetsApi.prioritized();
      setFormula(data.formula || "");
      setRows(data.assets || []);
    } catch (err) {
      setError(err.message || "Failed to load prioritized assets.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPrioritized();
  }, [loadPrioritized]);

  const columns = [
    {
      key: "priority_rank",
      label: "Rank",
      render: (r) => <span className="font-bold text-slate-100 tabular-nums">#{r.priority_rank}</span>,
    },
    {
      key: "asset",
      label: "Asset",
      render: (r) => (
        <div>
          <p className="font-medium text-teal-300">{r.asset.asset_code}</p>
          <p className="text-xs text-slate-400">{r.asset.name}</p>
        </div>
      ),
    },
    {
      key: "risk_score",
      label: "Priority Score",
      render: (r) => (
        <div className="flex items-center gap-2">
          <span className="text-base font-bold text-slate-100 tabular-nums">{r.risk_score}</span>
          <StatusBadge value={r.priority_tier} />
        </div>
      ),
    },
    {
      key: "criticality",
      label: "Criticality",
      render: (r) => <StatusBadge value={r.asset.criticality} />,
    },
    {
      key: "predicted_condition",
      label: "Predicted Condition",
      render: (r) =>
        r.latest_prediction ? (
          <StatusBadge value={r.latest_prediction.predicted_condition} />
        ) : (
          <span className="text-xs text-slate-500">Unscored ({r.asset.status})</span>
        ),
    },
    {
      key: "anomaly",
      label: "Anomaly Status",
      render: (r) =>
        r.latest_prediction ? (
          <StatusBadge
            value={
              r.latest_prediction.anomaly_status?.is_anomaly
                ? r.latest_prediction.anomaly_status?.anomaly_type
                : "NORMAL"
            }
          />
        ) : (
          <span className="text-xs text-slate-500">—</span>
        ),
    },
    {
      key: "risk_breakdown",
      label: "Explanation of Ranking",
      render: (r) => {
        const b = r.risk_breakdown;
        return (
          <div className="text-xs text-slate-300 whitespace-normal min-w-[260px]">
            Cond: <span className="font-semibold">{b.condition_risk}</span> + Anom:{" "}
            <span className="font-semibold">{b.anomaly_risk}</span> + Crit:{" "}
            <span className="font-semibold">{b.criticality_risk}</span> + Hist:{" "}
            <span className="font-semibold">{b.maintenance_history_risk}</span>{" "}
            <span className="text-slate-400">
              ({b.open_alerts} open alert(s), {b.open_work_orders} open WO(s))
            </span>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Maintenance Risk Prioritization</h2>
          <p className="text-xs text-slate-400">
            Assets ranked from highest to lowest maintenance urgency using transparent business scoring.
          </p>
        </div>
        <button
          type="button"
          onClick={loadPrioritized}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {formula ? (
        <div className="p-4 rounded-xl bg-navy-900 border border-navy-700 flex items-start gap-3 text-xs text-slate-300">
          <Info className="w-4 h-4 text-teal-400 shrink-0 mt-0.5" />
          <div>
            <p className="font-semibold text-slate-200">Transparent Scoring Formula</p>
            <p className="text-slate-400 mt-0.5">{formula}</p>
          </div>
        </div>
      ) : null}

      <DataTable
        columns={columns}
        rows={rows}
        keyField="priority_rank"
        loading={loading}
        error={error}
        onRetry={loadPrioritized}
        emptyTitle="No assets to prioritize"
        onRowClick={(r) => navigate(`/assets/${r.asset.id}`)}
      />
    </div>
  );
}
