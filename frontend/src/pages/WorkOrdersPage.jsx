import { Wrench } from "lucide-react";
import DataTable from "../components/ui/DataTable";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

// Clearly labelled Day 1 UI preview rows; work order CRUD & technician completion APIs are Day 3.
const PREVIEW_WORK_ORDERS = [
  {
    id: "preview-wo-1",
    asset_code: "PUMP-HYD-002 (Seed Preview)",
    priority: "HIGH",
    status: "IN_PROGRESS",
    assigned_to: "Carlos Reyes (Tech)",
    description: "Preview schema: Inspect cooling loop valve and internal pump seals.",
  },
];

export default function WorkOrdersPage() {
  const { user } = useAuth();

  const columns = [
    { key: "asset_code", label: "Asset" },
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
    { key: "assigned_to", label: "Assignee" },
    { key: "description", label: "Task Description" },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-100">Maintenance Work Orders</h2>
        <p className="text-xs text-slate-400">
          Signed in as <span className="text-slate-200 font-medium">{user?.role}</span>.
        </p>
      </div>

      <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
        <Wrench className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-100/90 space-y-1">
          <p className="font-semibold">Day 3 API Integration Pending (Preview Mode)</p>
          <p>
            The table below is a clearly labelled schema preview matching the seeded{" "}
            <code className="text-amber-200">work_orders</code> table. Assignment (
            <code>MAINTENANCE_MANAGER</code>) and repair-note completion (<code>TECHNICIAN</code>)
            endpoints will be connected on Day 3.
          </p>
        </div>
      </div>

      <DataTable columns={columns} rows={PREVIEW_WORK_ORDERS} />
    </div>
  );
}
