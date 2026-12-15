import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  Bell,
  CheckCircle2,
  Clock,
  Cpu,
  History,
  PauseCircle,
  PlayCircle,
  RefreshCw,
  Save,
  ShieldAlert,
  UserCheck,
  XCircle,
} from "lucide-react";
import { alertsApi, assetsApi, usersApi, workOrdersApi } from "../api/services";
import LifecycleStepper from "../components/ui/LifecycleStepper";
import Modal from "../components/ui/Modal";
import { ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRealtimeRefresh } from "../context/RealtimeContext";

const PRIORITY_OPTIONS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

function formatDateTime(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "—";
  return parsed.toLocaleString();
}

function toDatetimeLocalValue(isoString) {
  if (!isoString) return "";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(
    d.getHours()
  )}:${pad(d.getMinutes())}`;
}

export default function WorkOrderDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user, hasRole } = useAuth();
  const canManage = hasRole("ADMIN", "MAINTENANCE_MANAGER");
  const isTechnicianRole = user?.role === "TECHNICIAN";

  const [workOrder, setWorkOrder] = useState(null);
  const [asset, setAsset] = useState(null);
  const [linkedAlert, setLinkedAlert] = useState(null);
  const [technicians, setTechnicians] = useState([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorStatus, setErrorStatus] = useState(null);
  const [actionError, setActionError] = useState("");
  const [conflictBanner, setConflictBanner] = useState(false);

  // Manager edit form state
  const [editForm, setEditForm] = useState({
    assigned_to: "",
    priority: "MEDIUM",
    title: "",
    due_date: "",
    description: "",
    notes: "",
  });
  const [savingUpdate, setSavingUpdate] = useState(false);

  // Maintenance log form state
  const [logForm, setLogForm] = useState({
    action_type: "NOTE",
    repair_action: "",
    notes: "",
  });
  const [logError, setLogError] = useState("");
  const [savingLog, setSavingLog] = useState(false);

  // Confirmation modal for status transitions (COMPLETE / CANCEL / IN_PROGRESS / ON_HOLD)
  const [transitionModal, setTransitionModal] = useState({
    open: false,
    targetStatus: "",
    title: "",
    warning: "",
    destructive: false,
    notes: "",
    repair_action: "",
    completion_summary: "",
  });
  const [savingTransition, setSavingTransition] = useState(false);

  const mutationLockRef = useRef(false);

  const loadWorkOrder = useCallback(async () => {
    setLoading(true);
    setError(null);
    setErrorStatus(null);
    setConflictBanner(false);
    try {
      const wo = await workOrdersApi.get(id);
      setWorkOrder(wo);
      setEditForm({
        assigned_to: wo.assigned_to ? String(wo.assigned_to) : "",
        priority: wo.priority || "MEDIUM",
        title: wo.title || "",
        due_date: toDatetimeLocalValue(wo.due_date),
        description: wo.description || "",
        notes: "",
      });

      const secondaryRequests = [
        assetsApi.get(wo.asset_id).catch(() => null),
        wo.alert_id ? alertsApi.get(wo.alert_id).catch(() => null) : Promise.resolve(null),
        canManage ? usersApi.list("TECHNICIAN").catch(() => []) : Promise.resolve([]),
      ];
      const [assetData, alertData, techData] = await Promise.all(secondaryRequests);
      setAsset(assetData);
      setLinkedAlert(alertData);
      setTechnicians(techData || []);
    } catch (err) {
      setErrorStatus(err.status || 0);
      setError(err.message || "Failed to load work order details.");
    } finally {
      setLoading(false);
    }
  }, [id, canManage]);

  useEffect(() => {
    loadWorkOrder();
  }, [loadWorkOrder]);

  useRealtimeRefresh(
    ["work_order.assigned", "work_order.status_changed", "maintenance_log.recorded"],
    (ev) => {
      if (Number(ev?.data?.work_order_id) === Number(id)) {
        loadWorkOrder();
      }
    }
  );

  const handleManagerUpdate = async (e) => {
    e.preventDefault();
    if (!workOrder || mutationLockRef.current || savingUpdate) return;
    setActionError("");
    setConflictBanner(false);

    if (!editForm.description.trim()) {
      setActionError("Description cannot be blank.");
      return;
    }

    let dueDateIso = null;
    if (editForm.due_date) {
      const parsed = new Date(editForm.due_date);
      if (Number.isNaN(parsed.getTime())) {
        setActionError("Please enter a valid due date.");
        return;
      }
      dueDateIso = parsed.toISOString();
    }

    const payload = {
      version: workOrder.version,
      priority: editForm.priority,
      title: editForm.title.trim() || null,
      description: editForm.description.trim(),
      due_date: dueDateIso,
    };

    const nextAssigned = editForm.assigned_to ? Number(editForm.assigned_to) : null;
    if (nextAssigned !== workOrder.assigned_to) {
      if (nextAssigned === null) {
        if (workOrder.status !== "OPEN") {
          setActionError(
            "To unassign an active work order, select a replacement technician or cancel the work order."
          );
          return;
        }
        payload.assigned_to = null;
      } else {
        payload.assigned_to = nextAssigned;
      }
    }

    if (editForm.notes.trim()) {
      payload.notes = editForm.notes.trim();
    }

    mutationLockRef.current = true;
    setSavingUpdate(true);
    try {
      const updated = await workOrdersApi.update(workOrder.id, payload);
      setWorkOrder(updated);
      setEditForm((prev) => ({ ...prev, notes: "" }));
    } catch (err) {
      if (err.status === 409 && err.code === "CONCURRENT_MODIFICATION") {
        setConflictBanner(true);
      }
      setActionError(err.message || "Could not update work order.");
    } finally {
      setSavingUpdate(false);
      mutationLockRef.current = false;
    }
  };

  const openTransitionModal = (targetStatus) => {
    setActionError("");
    if (targetStatus === "CANCELLED") {
      setTransitionModal({
        open: true,
        targetStatus: "CANCELLED",
        title: `Cancel Work Order #${workOrder.id}`,
        warning:
          "Cancelling a work order permanently closes it and blocks further technician work or log entries.",
        destructive: true,
        notes: "",
        repair_action: "",
        completion_summary: "",
      });
      return;
    }

    if (targetStatus === "COMPLETED") {
      setTransitionModal({
        open: true,
        targetStatus: "COMPLETED",
        title: `Complete Work Order #${workOrder.id}`,
        warning:
          "Completing a work order is final, records a completion timestamp, and closes the task.",
        destructive: true,
        notes: "",
        repair_action: "",
        completion_summary: "",
      });
      return;
    }

    const labelMap = {
      IN_PROGRESS: workOrder.status === "ON_HOLD" ? "Resume Work Order" : "Start Work Order",
      ON_HOLD: "Place Work Order On Hold",
    };

    setTransitionModal({
      open: true,
      targetStatus,
      title: labelMap[targetStatus] || `Transition to ${targetStatus}`,
      warning: "",
      destructive: false,
      notes: "",
      repair_action: "",
      completion_summary: "",
    });
  };

  const handleConfirmTransition = async (e) => {
    e.preventDefault();
    if (!workOrder || mutationLockRef.current || savingTransition) return;

    setActionError("");
    setConflictBanner(false);

    const payload = {
      status: transitionModal.targetStatus,
      version: workOrder.version,
    };
    if (transitionModal.notes.trim()) {
      payload.notes = transitionModal.notes.trim();
    }
    if (transitionModal.repair_action.trim()) {
      payload.repair_action = transitionModal.repair_action.trim();
    }
    if (
      transitionModal.targetStatus === "COMPLETED" &&
      transitionModal.completion_summary.trim()
    ) {
      payload.completion_summary = transitionModal.completion_summary.trim();
    }

    mutationLockRef.current = true;
    setSavingTransition(true);
    try {
      const updated = await workOrdersApi.update(workOrder.id, payload);
      setWorkOrder(updated);
      setTransitionModal((prev) => ({ ...prev, open: false }));
    } catch (err) {
      if (err.status === 409 && err.code === "CONCURRENT_MODIFICATION") {
        setConflictBanner(true);
      }
      setActionError(err.message || "Status transition failed.");
      setTransitionModal((prev) => ({ ...prev, open: false }));
    } finally {
      setSavingTransition(false);
      mutationLockRef.current = false;
    }
  };

  const handleAddLog = async (e) => {
    e.preventDefault();
    if (!workOrder || mutationLockRef.current || savingLog) return;

    setLogError("");
    if (!logForm.notes.trim()) {
      setLogError("Maintenance log notes are required.");
      return;
    }
    if (logForm.action_type === "REPAIR_ACTION" && !logForm.repair_action.trim()) {
      setLogError("Please summarize the repair action performed.");
      return;
    }

    const payload = {
      action_type: logForm.action_type,
      notes: logForm.notes.trim(),
    };
    if (logForm.repair_action.trim()) {
      payload.repair_action = logForm.repair_action.trim();
    }

    mutationLockRef.current = true;
    setSavingLog(true);
    try {
      await workOrdersApi.addLog(workOrder.id, payload);
      const refreshed = await workOrdersApi.get(workOrder.id);
      setWorkOrder(refreshed);
      setLogForm({ action_type: "NOTE", repair_action: "", notes: "" });
    } catch (err) {
      setLogError(err.message || "Failed to record maintenance log.");
    } finally {
      setSavingLog(false);
      mutationLockRef.current = false;
    }
  };

  if (loading) {
    return <LoadingState message="Loading work order details and activity timeline..." />;
  }

  if (errorStatus === 403) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => navigate("/work-orders")}
          className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-teal-300"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Work Orders</span>
        </button>

        <div className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
          <ShieldAlert className="w-6 h-6 text-amber-300 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h2 className="text-sm font-semibold text-amber-200">Permission Denied</h2>
            <p className="text-xs text-amber-100/90">
              {error || "You are not authorized to view or modify this work order."}
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (error || !workOrder) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => navigate("/work-orders")}
          className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-teal-300"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Work Orders</span>
        </button>
        <ErrorState message={error || "Work order not found."} onRetry={loadWorkOrder} />
      </div>
    );
  }

  const isTerminal = workOrder.status === "COMPLETED" || workOrder.status === "CANCELLED";
  const isAssignedTechnician =
    isTechnicianRole && Number(workOrder.assigned_to) === Number(user?.id);
  const canSubmitLogs =
    workOrder.status !== "CANCELLED" && (canManage || isAssignedTechnician);
  const canExecuteTechnicianWorkflow =
    !isTerminal && (isAssignedTechnician || canManage) && workOrder.status !== "OPEN";

  const logs = workOrder.maintenance_logs || [];

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="space-y-1">
          <button
            type="button"
            onClick={() => navigate("/work-orders")}
            className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-teal-300"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Work Orders</span>
          </button>

          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-xl font-semibold text-slate-100">
              Work Order #{workOrder.id}
              {workOrder.title ? ` — ${workOrder.title}` : ""}
            </h2>
            <StatusBadge value={workOrder.status} />
            <StatusBadge value={workOrder.priority} />
            <span className="text-[11px] px-2 py-0.5 rounded bg-navy-800 border border-navy-700 text-slate-400">
              v{workOrder.version}
            </span>
          </div>
        </div>

        <button
          type="button"
          onClick={loadWorkOrder}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 border border-navy-600 text-slate-200 text-xs font-medium self-start md:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {/* Concurrent Update Conflict Banner */}
      {conflictBanner ? (
        <div className="p-4 rounded-xl bg-amber-500/15 border border-amber-500/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5 text-xs text-amber-100">
            <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Concurrent Update Detected</p>
              <p className="text-amber-100/80">
                Another user updated this work order while you were viewing it. Reload the latest
                state before saving changes.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={loadWorkOrder}
            className="px-3 py-1.5 rounded-lg bg-amber-500/25 hover:bg-amber-500/35 border border-amber-400/40 text-xs font-medium text-amber-100 shrink-0"
          >
            Reload Latest Version
          </button>
        </div>
      ) : null}

      {actionError ? (
        <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-200">
          {actionError}
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-start">
        {/* Left / Primary Column */}
        <div className="lg:col-span-2 space-y-5">
          {/* Workflow Lifecycle Visualization */}
          <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Work Order Lifecycle Stage
              </h3>
              <StatusBadge value={workOrder.status} />
            </div>
            <LifecycleStepper status={workOrder.status} />
          </div>

          {/* Task & Asset Overview */}
          <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-5">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2">
                Task Description
              </h3>
              <p className="text-sm text-slate-100 whitespace-pre-wrap leading-relaxed">
                {workOrder.description}
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 pt-4 border-t border-navy-800 text-xs">
              <div>
                <p className="text-slate-400">Assigned Technician</p>
                <p className="text-slate-100 font-medium mt-0.5 flex items-center gap-1.5">
                  <UserCheck className="w-3.5 h-3.5 text-teal-400" />
                  <span>{workOrder.assigned_to_name || "Unassigned"}</span>
                </p>
              </div>
              <div>
                <p className="text-slate-400">Created By</p>
                <p className="text-slate-100 font-medium mt-0.5">
                  {workOrder.created_by_name || `User #${workOrder.created_by}`}
                </p>
              </div>
              <div>
                <p className="text-slate-400">Due Date</p>
                <p className="text-slate-100 font-medium mt-0.5 tabular-nums">
                  {formatDateTime(workOrder.due_date)}
                </p>
              </div>
              <div>
                <p className="text-slate-400">Created At</p>
                <p className="text-slate-200 mt-0.5 tabular-nums">
                  {formatDateTime(workOrder.created_at)}
                </p>
              </div>
              <div>
                <p className="text-slate-400">Last Updated</p>
                <p className="text-slate-200 mt-0.5 tabular-nums">
                  {formatDateTime(workOrder.updated_at)}
                </p>
              </div>
              <div>
                <p className="text-slate-400">Completed At</p>
                <p className="text-slate-200 mt-0.5 tabular-nums">
                  {formatDateTime(workOrder.completed_at)}
                </p>
              </div>
            </div>

            {/* Asset Information */}
            <div className="pt-4 border-t border-navy-800">
              <div className="flex items-center justify-between gap-2 mb-2.5">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                  <Cpu className="w-3.5 h-3.5 text-teal-400" />
                  <span>Target Asset</span>
                </h4>
                <Link
                  to={`/assets/${workOrder.asset_id}`}
                  className="text-xs text-teal-300 hover:text-teal-200 font-medium"
                >
                  Open Asset Detail →
                </Link>
              </div>

              {asset ? (
                <div className="p-3.5 rounded-lg bg-navy-800/70 border border-navy-700 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                  <div>
                    <p className="text-slate-400">Asset Code & Name</p>
                    <p className="text-slate-100 font-medium mt-0.5">
                      {asset.asset_code} — {asset.name}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-400">Type & Location</p>
                    <p className="text-slate-200 mt-0.5">
                      {asset.asset_type} · {asset.location}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-400">Criticality</p>
                    <div className="mt-1">
                      <StatusBadge value={asset.criticality} />
                    </div>
                  </div>
                  <div>
                    <p className="text-slate-400">Operational Status</p>
                    <div className="mt-1">
                      <StatusBadge value={asset.status} />
                    </div>
                  </div>
                </div>
              ) : (
                <p className="text-xs text-slate-300">
                  {workOrder.asset_code || `Asset #${workOrder.asset_id}`}
                </p>
              )}
            </div>

            {/* Linked Alert Information */}
            {workOrder.alert_id ? (
              <div className="pt-4 border-t border-navy-800">
                <div className="flex items-center justify-between gap-2 mb-2.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                    <Bell className="w-3.5 h-3.5 text-amber-400" />
                    <span>Linked Alert #{workOrder.alert_id}</span>
                  </h4>
                  {canManage ? (
                    <Link
                      to="/alerts"
                      className="text-xs text-teal-300 hover:text-teal-200 font-medium"
                    >
                      View Alerts →
                    </Link>
                  ) : null}
                </div>

                {linkedAlert ? (
                  <div className="p-3.5 rounded-lg bg-amber-500/5 border border-amber-500/25 space-y-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-100">{linkedAlert.alert_type}</span>
                      <StatusBadge value={linkedAlert.severity} />
                      <StatusBadge value={linkedAlert.status} />
                      <span className="text-slate-400 ml-auto tabular-nums">
                        {formatDateTime(linkedAlert.created_at)}
                      </span>
                    </div>
                    <p className="text-slate-300">{linkedAlert.description}</p>
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">
                    Alert #{workOrder.alert_id} linked (details unavailable).
                  </p>
                )}
              </div>
            ) : null}
          </div>

          {/* Maintenance Log Timeline */}
          <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-5">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
                <History className="w-4 h-4 text-teal-400" />
                <span>Maintenance Activity Timeline</span>
              </h3>
              <span className="text-xs text-slate-400">{logs.length} event(s)</span>
            </div>

            {logs.length === 0 ? (
              <p className="text-xs text-slate-400">No maintenance log entries recorded yet.</p>
            ) : (
              <ol className="relative border-l border-navy-700 ml-2.5 space-y-5">
                {logs.map((entry) => (
                  <li key={entry.id} className="ml-5">
                    <span className="absolute -left-1.5 mt-1.5 w-3 h-3 rounded-full bg-teal-400 border-2 border-navy-900" />
                    <div className="p-3.5 rounded-lg bg-navy-800/60 border border-navy-700/80 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge value={entry.action_type} />
                          {entry.new_status &&
                          entry.previous_status !== entry.new_status ? (
                            <span className="text-[11px] text-slate-300 bg-navy-900 px-2 py-0.5 rounded border border-navy-700">
                              {entry.previous_status || "NEW"} → {entry.new_status}
                            </span>
                          ) : null}
                        </div>
                        <span className="text-[11px] text-slate-400 tabular-nums flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {formatDateTime(entry.created_at)}
                        </span>
                      </div>

                      {entry.repair_action ? (
                        <p className="text-xs font-medium text-teal-200">
                          Repair Action: {entry.repair_action}
                        </p>
                      ) : null}

                      <p className="text-xs text-slate-200 whitespace-pre-wrap">{entry.notes}</p>

                      {entry.completion_summary ? (
                        <div className="p-2.5 rounded bg-emerald-500/10 border border-emerald-500/25 text-xs text-emerald-200">
                          <span className="font-semibold">Completion Summary: </span>
                          {entry.completion_summary}
                        </div>
                      ) : null}

                      <div className="flex items-center gap-2 pt-1 text-[11px] text-slate-400">
                        <span>
                          By{" "}
                          <strong className="text-slate-200">
                            {entry.author_name || `User #${entry.technician_id}`}
                          </strong>
                        </span>
                        {entry.author_role ? <StatusBadge value={entry.author_role} /> : null}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            )}

            {/* Add Immutable Log Entry Form */}
            {canSubmitLogs ? (
              <form
                onSubmit={handleAddLog}
                className="pt-4 border-t border-navy-800 space-y-3"
              >
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Add Repair Note / Activity Log
                </h4>

                {logError ? (
                  <div className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-200">
                    {logError}
                  </div>
                ) : null}

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs text-slate-400 mb-1">Entry Type</label>
                    <select
                      value={logForm.action_type}
                      onChange={(e) =>
                        setLogForm((prev) => ({ ...prev, action_type: e.target.value }))
                      }
                      className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                    >
                      <option value="NOTE">General Note</option>
                      <option value="REPAIR_ACTION">Repair Action</option>
                    </select>
                  </div>

                  <div className="sm:col-span-2">
                    <label className="block text-xs text-slate-400 mb-1">
                      Repair Action Summary{" "}
                      {logForm.action_type === "REPAIR_ACTION" ? (
                        <span className="text-red-400">*</span>
                      ) : (
                        "(Optional)"
                      )}
                    </label>
                    <input
                      type="text"
                      maxLength={200}
                      value={logForm.repair_action}
                      onChange={(e) =>
                        setLogForm((prev) => ({ ...prev, repair_action: e.target.value }))
                      }
                      placeholder="e.g., Replaced proportional valve seal kit and pressure-tested line"
                      className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs text-slate-400 mb-1">
                    Notes <span className="text-red-400">*</span>
                  </label>
                  <textarea
                    rows={3}
                    required
                    value={logForm.notes}
                    onChange={(e) =>
                      setLogForm((prev) => ({ ...prev, notes: e.target.value }))
                    }
                    placeholder="Record diagnostic observations, measurements, parts used, or test checks..."
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={savingLog}
                    className="px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-50"
                  >
                    {savingLog ? "Saving Entry..." : "Append Log Entry"}
                  </button>
                </div>
              </form>
            ) : null}
          </div>
        </div>

        {/* Right Column — Role-Based Actions */}
        <div className="space-y-5">
          {/* Terminal Banner */}
          {isTerminal ? (
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-2">
              <div className="flex items-center gap-2">
                {workOrder.status === "COMPLETED" ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-400" />
                ) : (
                  <XCircle className="w-5 h-5 text-slate-400" />
                )}
                <h3 className="text-sm font-semibold text-slate-100">
                  Work Order {workOrder.status === "COMPLETED" ? "Completed" : "Cancelled"}
                </h3>
              </div>
              <p className="text-xs text-slate-400">
                This work order is in a terminal state and can no longer be edited or transitioned.
              </p>
            </div>
          ) : null}

          {/* Workflow Status Actions (Technician or Manager on active assigned tasks) */}
          {canExecuteTechnicianWorkflow ? (
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-3">
              <h3 className="text-sm font-semibold text-slate-100">Workflow Status Actions</h3>
              <p className="text-xs text-slate-400">
                Advance task execution status. All status changes require confirmation and are
                audited.
              </p>

              <div className="space-y-2 pt-1">
                {(workOrder.status === "ASSIGNED" || workOrder.status === "ON_HOLD") ? (
                  <button
                    type="button"
                    disabled={savingTransition}
                    onClick={() => openTransitionModal("IN_PROGRESS")}
                    className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-50"
                  >
                    <PlayCircle className="w-4 h-4" />
                    <span>
                      {workOrder.status === "ON_HOLD"
                        ? "Resume Work (In Progress)"
                        : "Start Work (In Progress)"}
                    </span>
                  </button>
                ) : null}

                {(workOrder.status === "ASSIGNED" || workOrder.status === "IN_PROGRESS") ? (
                  <button
                    type="button"
                    disabled={savingTransition}
                    onClick={() => openTransitionModal("ON_HOLD")}
                    className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/30 text-amber-200 font-semibold text-xs disabled:opacity-50"
                  >
                    <PauseCircle className="w-4 h-4" />
                    <span>Place On Hold</span>
                  </button>
                ) : null}

                <button
                  type="button"
                  disabled={savingTransition}
                  onClick={() => openTransitionModal("COMPLETED")}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold text-xs disabled:opacity-50"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  <span>Complete Work Order</span>
                </button>
              </div>
            </div>
          ) : null}

          {/* Manager / Admin Controls */}
          {canManage && !isTerminal ? (
            <div className="bg-navy-900 border border-navy-700 rounded-xl p-5 space-y-4">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  Assignment & Dispatch Controls
                </h3>
                <p className="text-xs text-slate-400 mt-0.5">
                  Assign technicians, update priority, reschedule due date, or cancel.
                </p>
              </div>

              <form onSubmit={handleManagerUpdate} className="space-y-3">
                <div>
                  <label className="block text-xs text-slate-300 mb-1">Assign / Reassign</label>
                  <select
                    value={editForm.assigned_to}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, assigned_to: e.target.value }))
                    }
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  >
                    {workOrder.status === "OPEN" ? (
                      <option value="">Unassigned (OPEN)</option>
                    ) : null}
                    {technicians.map((tech) => (
                      <option key={tech.id} value={tech.id}>
                        {tech.name} ({tech.email})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">Priority</label>
                  <select
                    value={editForm.priority}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, priority: e.target.value }))
                    }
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
                  <label className="block text-xs text-slate-300 mb-1">Title</label>
                  <input
                    type="text"
                    maxLength={160}
                    value={editForm.title}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, title: e.target.value }))
                    }
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">Due Date</label>
                  <input
                    type="datetime-local"
                    value={editForm.due_date}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, due_date: e.target.value }))
                    }
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">Description</label>
                  <textarea
                    rows={3}
                    required
                    value={editForm.description}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, description: e.target.value }))
                    }
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Dispatch Note (Optional)
                  </label>
                  <input
                    type="text"
                    value={editForm.notes}
                    onChange={(e) =>
                      setEditForm((prev) => ({ ...prev, notes: e.target.value }))
                    }
                    placeholder="Reason for reassignment or priority update..."
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                </div>

                <button
                  type="submit"
                  disabled={savingUpdate}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-50"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{savingUpdate ? "Saving Changes..." : "Save Dispatch Changes"}</span>
                </button>
              </form>

              <div className="pt-3 border-t border-navy-800">
                <button
                  type="button"
                  disabled={savingTransition}
                  onClick={() => openTransitionModal("CANCELLED")}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-red-500/15 hover:bg-red-500/25 border border-red-500/30 text-red-200 font-medium text-xs disabled:opacity-50"
                >
                  <XCircle className="w-4 h-4" />
                  <span>Cancel Work Order</span>
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>

      {/* Transition / Destructive Action Confirmation Modal */}
      <Modal
        open={transitionModal.open}
        title={transitionModal.title}
        onClose={() => {
          if (!savingTransition) {
            setTransitionModal((prev) => ({ ...prev, open: false }));
          }
        }}
      >
        <form onSubmit={handleConfirmTransition} className="space-y-4">
          {transitionModal.warning ? (
            <div
              className={`p-3 rounded-lg border text-xs ${
                transitionModal.targetStatus === "CANCELLED"
                  ? "bg-red-500/10 border-red-500/30 text-red-200"
                  : "bg-amber-500/10 border-amber-500/30 text-amber-200"
              }`}
            >
              {transitionModal.warning}
            </div>
          ) : null}

          {transitionModal.targetStatus === "COMPLETED" ? (
            <>
              <div>
                <label className="block text-xs text-slate-300 mb-1">
                  Final Repair Action (Optional)
                </label>
                <input
                  type="text"
                  maxLength={200}
                  value={transitionModal.repair_action}
                  onChange={(e) =>
                    setTransitionModal((prev) => ({
                      ...prev,
                      repair_action: e.target.value,
                    }))
                  }
                  placeholder="e.g., Replaced pump shaft seal and bled line"
                  className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-300 mb-1">
                  Completion Summary (Optional)
                </label>
                <textarea
                  rows={3}
                  value={transitionModal.completion_summary}
                  onChange={(e) =>
                    setTransitionModal((prev) => ({
                      ...prev,
                      completion_summary: e.target.value,
                    }))
                  }
                  placeholder="Summarize verification checks and post-repair status..."
                  className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                />
              </div>
            </>
          ) : (
            <div>
              <label className="block text-xs text-slate-300 mb-1">
                {transitionModal.targetStatus === "CANCELLED"
                  ? "Cancellation Reason (Optional)"
                  : "Activity Note (Optional)"}
              </label>
              <textarea
                rows={3}
                value={transitionModal.notes}
                onChange={(e) =>
                  setTransitionModal((prev) => ({ ...prev, notes: e.target.value }))
                }
                placeholder="Provide context for the maintenance history log..."
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              />
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={savingTransition}
              onClick={() => setTransitionModal((prev) => ({ ...prev, open: false }))}
              className="px-4 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 text-xs text-slate-300 disabled:opacity-50"
            >
              Back
            </button>
            <button
              type="submit"
              disabled={savingTransition}
              className={`px-4 py-2 rounded-lg font-semibold text-xs disabled:opacity-50 ${
                transitionModal.targetStatus === "CANCELLED"
                  ? "bg-red-500 hover:bg-red-400 text-white"
                  : transitionModal.targetStatus === "COMPLETED"
                  ? "bg-emerald-500 hover:bg-emerald-400 text-navy-950"
                  : "bg-teal-500 hover:bg-teal-400 text-navy-950"
              }`}
            >
              {savingTransition
                ? "Updating..."
                : transitionModal.targetStatus === "CANCELLED"
                ? "Confirm Cancellation"
                : transitionModal.targetStatus === "COMPLETED"
                ? "Confirm Completion"
                : "Confirm Status Update"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
