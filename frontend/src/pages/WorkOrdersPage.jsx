import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  FilterX,
  LayoutGrid,
  List,
  Plus,
  RefreshCw,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { alertsApi, assetsApi, usersApi, workOrdersApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import LifecycleStepper from "../components/ui/LifecycleStepper";
import Modal from "../components/ui/Modal";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRealtimeRefresh } from "../context/RealtimeContext";
import { formatDateTime } from "../utils/diagnostics";

const STATUS_OPTIONS = [
  "OPEN",
  "ASSIGNED",
  "IN_PROGRESS",
  "ON_HOLD",
  "COMPLETED",
  "CANCELLED",
];
const PRIORITY_OPTIONS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

const EMPTY_CREATE_FORM = {
  asset_id: "",
  alert_id: "",
  assigned_to: "",
  title: "",
  priority: "MEDIUM",
  due_date: "",
  description: "",
};

export default function WorkOrdersPage() {
  const { user, hasRole } = useAuth();
  const canManage = hasRole("ADMIN", "MAINTENANCE_MANAGER");
  const isTechnician = user?.role === "TECHNICIAN";
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [workOrders, setWorkOrders] = useState([]);
  const [assets, setAssets] = useState([]);
  const [technicians, setTechnicians] = useState([]);
  const [activeAlerts, setActiveAlerts] = useState([]);
  const [viewMode, setViewMode] = useState("TABLE");

  const [statusFilter, setStatusFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [assetFilter, setAssetFilter] = useState("");
  const [assigneeFilter, setAssigneeFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_CREATE_FORM);
  const [formError, setFormError] = useState("");
  const [duplicateWorkOrderId, setDuplicateWorkOrderId] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const submitLockRef = useRef(false);

  const loadMetadata = useCallback(async () => {
    try {
      const assetRows = await assetsApi.list();
      setAssets(assetRows);

      if (canManage) {
        const [techRows, alertRows] = await Promise.all([
          usersApi.list("TECHNICIAN"),
          alertsApi.list(),
        ]);
        setTechnicians(techRows);
        setActiveAlerts(alertRows.filter((a) => a.status !== "RESOLVED"));
      }
    } catch {
      // Metadata failure is handled non-fatally; main work order query reports primary errors.
    }
  }, [canManage]);

  const loadWorkOrders = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const params = {};
      if (statusFilter) params.status = statusFilter;
      if (priorityFilter) params.priority = priorityFilter;
      if (assetFilter) params.asset_id = assetFilter;
      if (canManage && assigneeFilter) params.assigned_to = assigneeFilter;

      const rows = await workOrdersApi.list(params);
      setWorkOrders(rows);
    } catch (err) {
      if (err.status === 403) {
        setPermissionDenied(true);
      } else {
        setError(err.message || "Failed to load work orders.");
      }
    } finally {
      setLoading(false);
    }
  }, [statusFilter, priorityFilter, assetFilter, assigneeFilter, canManage]);

  useEffect(() => {
    loadMetadata();
  }, [loadMetadata]);

  useEffect(() => {
    loadWorkOrders();
  }, [loadWorkOrders]);

  useRealtimeRefresh(
    [
      "work_order.created",
      "work_order.assigned",
      "work_order.status_changed",
      "maintenance_log.recorded",
    ],
    loadWorkOrders
  );

  useEffect(() => {
    if (!canManage) return;
    const shouldCreate = searchParams.get("create");
    const preAsset = searchParams.get("asset_id") || "";
    const preAlert = searchParams.get("alert_id") || "";
    if (shouldCreate === "1" || preAlert) {
      setForm({
        ...EMPTY_CREATE_FORM,
        asset_id: preAsset,
        alert_id: preAlert,
        priority: preAlert ? "HIGH" : "MEDIUM",
      });
      setFormError("");
      setDuplicateWorkOrderId(null);
      setCreateOpen(true);
      setSearchParams({}, { replace: true });
    }
  }, [canManage, searchParams, setSearchParams]);

  const handleAlertSelect = (alertIdStr) => {
    const matched = activeAlerts.find((a) => String(a.id) === alertIdStr);
    setForm((prev) => ({
      ...prev,
      alert_id: alertIdStr,
      asset_id: matched ? String(matched.asset_id) : prev.asset_id,
      priority: matched && matched.severity ? matched.severity : prev.priority,
      description:
        !prev.description && matched
          ? `Investigate alert (${matched.alert_type}): ${matched.description}`
          : prev.description,
    }));
  };

  const openCreateModal = () => {
    setForm(EMPTY_CREATE_FORM);
    setFormError("");
    setDuplicateWorkOrderId(null);
    setCreateOpen(true);
  };

  const handleCreateSubmit = async (e) => {
    e.preventDefault();
    if (submitLockRef.current || submitting) return;

    setFormError("");
    setDuplicateWorkOrderId(null);

    if (!form.asset_id && !form.alert_id) {
      setFormError("Please select an asset or a linked alert.");
      return;
    }
    if (!form.description.trim()) {
      setFormError("A maintenance task description is required.");
      return;
    }

    let dueDateIso = null;
    if (form.due_date) {
      const parsed = new Date(form.due_date);
      if (Number.isNaN(parsed.getTime())) {
        setFormError("Please enter a valid due date and time.");
        return;
      }
      dueDateIso = parsed.toISOString();
    }

    const payload = {
      priority: form.priority,
      description: form.description.trim(),
    };
    if (form.asset_id) payload.asset_id = Number(form.asset_id);
    if (form.alert_id) payload.alert_id = Number(form.alert_id);
    if (form.assigned_to) payload.assigned_to = Number(form.assigned_to);
    if (form.title.trim()) payload.title = form.title.trim();
    if (dueDateIso) payload.due_date = dueDateIso;

    submitLockRef.current = true;
    setSubmitting(true);
    try {
      const created = await workOrdersApi.create(payload);
      setCreateOpen(false);
      await loadWorkOrders();
      navigate(`/work-orders/${created.id}`);
    } catch (err) {
      if (err.code === "DUPLICATE_WORK_ORDER" && err.details?.existing_work_order_id) {
        setDuplicateWorkOrderId(err.details.existing_work_order_id);
      }
      setFormError(err.message || "Failed to create work order.");
    } finally {
      setSubmitting(false);
      submitLockRef.current = false;
    }
  };

  const clearFilters = () => {
    setStatusFilter("");
    setPriorityFilter("");
    setAssetFilter("");
    setAssigneeFilter("");
  };

  const hasActiveFilters = Boolean(
    statusFilter || priorityFilter || assetFilter || assigneeFilter
  );

  const statusSummary = ["OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED"].map((st) => ({
    status: st,
    count: workOrders.filter((w) => w.status === st).length,
  }));

  const columns = [
    {
      key: "id",
      label: "Work Order",
      tdClassName: "whitespace-normal min-w-[180px] max-w-xs",
      render: (row) => (
        <div>
          <p className="text-xs font-semibold text-teal-300">
            #{row.id} {row.title ? `— ${row.title}` : ""}
          </p>
          <p className="text-xs text-slate-400 line-clamp-1 mt-0.5">{row.description}</p>
        </div>
      ),
    },
    {
      key: "asset_code",
      label: "Asset",
      render: (row) => (
        <span className="text-xs font-mono font-medium text-slate-200">
          {row.asset_code || `Asset #${row.asset_id}`}
        </span>
      ),
    },
    {
      key: "priority",
      label: "Priority",
      render: (row) => <StatusBadge value={row.priority} />,
    },
    {
      key: "status",
      label: "Status & Progress",
      render: (row) => (
        <div className="space-y-1.5">
          <StatusBadge value={row.status} />
          <LifecycleStepper status={row.status} compact />
        </div>
      ),
    },
    {
      key: "assigned_to_name",
      label: "Assigned Technician",
      render: (row) => (
        <span className={`text-xs ${row.assigned_to_name ? "text-slate-200" : "text-slate-500"}`}>
          {row.assigned_to_name || "Unassigned"}
        </span>
      ),
    },
    {
      key: "alert_id",
      label: "Alert",
      render: (row) =>
        row.alert_id ? (
          <span className="text-xs px-2 py-0.5 rounded bg-navy-800 border border-navy-600 text-amber-300">
            Alert #{row.alert_id}
          </span>
        ) : (
          <span className="text-xs text-slate-500">—</span>
        ),
    },
    {
      key: "due_date",
      label: "Due Date",
      render: (row) => (
        <span className="text-xs text-slate-300 tabular-nums">
          {formatDateTime(row.due_date)}
        </span>
      ),
    },
    {
      key: "actions",
      label: "",
      render: (row) => (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            navigate(`/work-orders/${row.id}`);
          }}
          className="inline-flex items-center gap-1 text-xs font-medium text-teal-300 hover:text-teal-200"
        >
          <span>Details</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            {isTechnician ? "My Assigned Work Orders" : "Maintenance Work Orders"}
          </h2>
          <p className="text-xs text-slate-400">
            {isTechnician
              ? "View assigned tasks, log repair actions, and complete active maintenance work."
              : "Dispatch, assign, prioritize, and track pump and hydraulic maintenance workflows."}
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <div className="inline-flex rounded-lg bg-navy-900 border border-navy-700 p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("TABLE")}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs font-medium ${
                viewMode === "TABLE" ? "bg-teal-500/15 text-teal-300" : "text-slate-400"
              }`}
              title="Table View"
            >
              <List className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Table</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("CARDS")}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs font-medium ${
                viewMode === "CARDS" ? "bg-teal-500/15 text-teal-300" : "text-slate-400"
              }`}
              title="Card View"
            >
              <LayoutGrid className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Cards</span>
            </button>
          </div>

          <button
            type="button"
            onClick={loadWorkOrders}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 border border-navy-600 text-slate-200 text-xs font-medium"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>

          {canManage ? (
            <button
              type="button"
              onClick={openCreateModal}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs"
            >
              <Plus className="w-4 h-4" />
              <span>Create Work Order</span>
            </button>
          ) : null}
        </div>
      </div>

      {/* Status KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {statusSummary.map((item) => (
          <button
            key={item.status}
            type="button"
            onClick={() =>
              setStatusFilter((prev) => (prev === item.status ? "" : item.status))
            }
            className={`text-left p-3.5 rounded-xl border transition-colors ${
              statusFilter === item.status
                ? "bg-teal-500/10 border-teal-500/40"
                : "bg-navy-900 border-navy-700 hover:border-navy-600"
            }`}
          >
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              {item.status.replace(/_/g, " ")}
            </p>
            <p className="text-xl font-bold text-slate-100 mt-1 tabular-nums">
              {loading ? "—" : item.count}
            </p>
          </button>
        ))}
      </div>

      {/* Filters */}
      <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
          <div>
            <label className="block text-xs text-slate-400 mb-1">Status</label>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            >
              <option value="">All Statuses</option>
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-400 mb-1">Priority</label>
            <select
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            >
              <option value="">All Priorities</option>
              {PRIORITY_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-400 mb-1">Asset</label>
            <select
              value={assetFilter}
              onChange={(e) => setAssetFilter(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            >
              <option value="">All Assets</option>
              {assets.map((asset) => (
                <option key={asset.id} value={asset.id}>
                  {asset.asset_code} — {asset.name}
                </option>
              ))}
            </select>
          </div>

          {canManage ? (
            <div>
              <label className="block text-xs text-slate-400 mb-1">Assigned Technician</label>
              <select
                value={assigneeFilter}
                onChange={(e) => setAssigneeFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">All Technicians</option>
                {technicians.map((tech) => (
                  <option key={tech.id} value={tech.id}>
                    {tech.name} ({tech.email})
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div className="hidden lg:block" />
          )}

          <div className="flex items-center justify-between lg:justify-end gap-2">
            {hasActiveFilters ? (
              <button
                type="button"
                onClick={clearFilters}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 border border-navy-600 text-xs text-slate-300"
              >
                <FilterX className="w-3.5 h-3.5" />
                <span>Clear Filters</span>
              </button>
            ) : (
              <span className="text-xs text-slate-500">
                {loading ? "Updating..." : `${workOrders.length} record(s)`}
              </span>
            )}
          </div>
        </div>
      </div>

      {permissionDenied ? (
        <div className="p-5 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
          <ShieldAlert className="w-5 h-5 text-amber-300 shrink-0 mt-0.5" />
          <div className="text-xs text-amber-100 space-y-1">
            <p className="font-semibold">Permission Denied</p>
            <p>Your account role is not authorized to query this work order scope.</p>
          </div>
        </div>
      ) : viewMode === "CARDS" ? (
        loading ? (
          <LoadingState message="Loading work orders..." />
        ) : error ? (
          <ErrorState message={error} onRetry={loadWorkOrders} />
        ) : workOrders.length === 0 ? (
          <EmptyState
            title={isTechnician ? "No work orders assigned to you" : "No work orders found"}
            description={
              hasActiveFilters
                ? "No work orders match the active filters. Try clearing one or more filters."
                : "Create a work order to begin tracking maintenance execution."
            }
          />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {workOrders.map((wo) => (
              <button
                key={wo.id}
                type="button"
                onClick={() => navigate(`/work-orders/${wo.id}`)}
                className="text-left p-4 rounded-xl bg-navy-900 border border-navy-700 hover:border-teal-500/40 transition-colors space-y-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold text-teal-300">
                      Work Order #{wo.id} · {wo.asset_code || `Asset #${wo.asset_id}`}
                    </p>
                    <p className="text-sm font-semibold text-slate-100 mt-0.5 line-clamp-1">
                      {wo.title || wo.description}
                    </p>
                  </div>
                  <StatusBadge value={wo.priority} />
                </div>

                <p className="text-xs text-slate-400 line-clamp-2">{wo.description}</p>

                <div className="flex items-center justify-between gap-2 pt-2 border-t border-navy-800">
                  <StatusBadge value={wo.status} />
                  <LifecycleStepper status={wo.status} compact />
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <UserCheck className="w-3 h-3 text-teal-400" />
                    {wo.assigned_to_name || "Unassigned"}
                  </span>
                  <span className="tabular-nums">Due: {formatDateTime(wo.due_date)}</span>
                </div>
              </button>
            ))}
          </div>
        )
      ) : (
        <DataTable
          compact
          columns={columns}
          rows={workOrders}
          loading={loading}
          error={error}
          onRetry={loadWorkOrders}
          onRowClick={(row) => navigate(`/work-orders/${row.id}`)}
          emptyTitle={
            isTechnician ? "No work orders assigned to you" : "No work orders found"
          }
          emptyDescription={
            hasActiveFilters
              ? "No work orders match the active filters. Try clearing one or more filters."
              : isTechnician
              ? "When a maintenance manager assigns a task to your account, it will appear here."
              : "Create a work order from this page or from an active alert to start tracking maintenance."
          }
        />
      )}

      {/* Create Work Order Modal (ADMIN / MAINTENANCE_MANAGER) */}
      <Modal
        open={createOpen}
        title="Create Maintenance Work Order"
        onClose={() => {
          if (!submitting) setCreateOpen(false);
        }}
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          {formError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-200 space-y-2">
              <p>{formError}</p>
              {duplicateWorkOrderId ? (
                <button
                  type="button"
                  onClick={() => {
                    setCreateOpen(false);
                    navigate(`/work-orders/${duplicateWorkOrderId}`);
                  }}
                  className="inline-flex items-center gap-1 text-teal-300 hover:text-teal-200 font-medium underline"
                >
                  Open Existing Work Order #{duplicateWorkOrderId}
                </button>
              ) : null}
            </div>
          ) : null}

          <div>
            <label className="block text-xs text-slate-300 mb-1">
              Target Asset <span className="text-red-400">*</span>
            </label>
            <select
              value={form.asset_id}
              onChange={(e) => setForm((prev) => ({ ...prev, asset_id: e.target.value }))}
              required={!form.alert_id}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            >
              <option value="">Select asset...</option>
              {assets.map((asset) => (
                <option key={asset.id} value={asset.id}>
                  {asset.asset_code} — {asset.name} ({asset.criticality})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">
              Link Active Alert (Optional)
            </label>
            <select
              value={form.alert_id}
              onChange={(e) => handleAlertSelect(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            >
              <option value="">No linked alert</option>
              {activeAlerts
                .filter((a) => !form.asset_id || String(a.asset_id) === String(form.asset_id))
                .map((alert) => (
                  <option key={alert.id} value={alert.id}>
                    #{alert.id} [{alert.severity}] {alert.alert_type} — Asset #{alert.asset_id}
                  </option>
                ))}
            </select>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Title (Optional)</label>
            <input
              type="text"
              maxLength={160}
              value={form.title}
              onChange={(e) => setForm((prev) => ({ ...prev, title: e.target.value }))}
              placeholder="e.g., Inspect hydraulic seal and suction line"
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-300 mb-1">Priority</label>
              <select
                value={form.priority}
                onChange={(e) => setForm((prev) => ({ ...prev, priority: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                {PRIORITY_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-300 mb-1">Assign Technician</label>
              <select
                value={form.assigned_to}
                onChange={(e) => setForm((prev) => ({ ...prev, assigned_to: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">Leave Unassigned (OPEN)</option>
                {technicians.map((tech) => (
                  <option key={tech.id} value={tech.id}>
                    {tech.name} ({tech.email})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Due Date (Optional)</label>
            <input
              type="datetime-local"
              value={form.due_date}
              onChange={(e) => setForm((prev) => ({ ...prev, due_date: e.target.value }))}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">
              Task Description <span className="text-red-400">*</span>
            </label>
            <textarea
              rows={3}
              required
              value={form.description}
              onChange={(e) => setForm((prev) => ({ ...prev, description: e.target.value }))}
              placeholder="Describe the inspection, fault symptoms, or required repair..."
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={submitting}
              onClick={() => setCreateOpen(false)}
              className="px-4 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 text-xs text-slate-300 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-50"
            >
              {submitting ? "Creating..." : "Create Work Order"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
