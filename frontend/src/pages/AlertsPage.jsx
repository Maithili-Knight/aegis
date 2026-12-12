import { BellRing } from "lucide-react";
import DataTable from "../components/ui/DataTable";
import StatusBadge from "../components/ui/StatusBadge";

// Clearly labelled Day 1 UI preview rows; live alerts API endpoints are scheduled for Day 2/3.
const PREVIEW_ALERTS = [
  {
    id: "preview-1",
    asset_code: "PUMP-HYD-002 (Seed Preview)",
    alert_type: "THRESHOLD_TS1",
    severity: "HIGH",
    status: "OPEN",
    description: "Preview schema: TS1 oil temperature exceeded 55.0 C upper threshold.",
  },
];

export default function AlertsPage() {
  const columns = [
    { key: "asset_code", label: "Asset" },
    { key: "alert_type", label: "Alert Type" },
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
    { key: "description", label: "Description" },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-100">Maintenance Alerts</h2>
        <p className="text-xs text-slate-400">
          Threshold-triggered alerts are persisted in the backend during sensor ingestion.
        </p>
      </div>

      <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
        <BellRing className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-100/90 space-y-1">
          <p className="font-semibold">Day 2 / Day 3 API Integration Pending (Preview Mode)</p>
          <p>
            The row below is a clearly labelled schema preview matching the seeded{" "}
            <code className="text-amber-200">alerts</code> table. Dedicated alert listing,
            acknowledgement, and ML-driven anomaly alert endpoints will be wired on Day 2/3.
          </p>
        </div>
      </div>

      <DataTable columns={columns} rows={PREVIEW_ALERTS} />
    </div>
  );
}
