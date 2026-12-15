import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Database,
  GitBranch,
  Layers,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { mlOpsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import Modal from "../components/ui/Modal";
import SectionCard from "../components/ui/SectionCard";
import StatCard from "../components/ui/StatCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRealtimeRefresh } from "../context/RealtimeContext";
import { formatDateTime } from "../utils/diagnostics";

const OUTCOME_CATEGORIES = [
  {
    value: "CONFIRMED_FAILURE",
    label: "Confirmed Failure (Eligible if telemetry valid)",
    requiresClass: true,
  },
  {
    value: "CONFIRMED_NO_FAILURE",
    label: "Confirmed No Failure — Class 0 (Eligible if telemetry valid)",
    requiresClass: false,
  },
  {
    value: "CORRECTIVE_ACTION_PERFORMED",
    label: "Corrective Action Performed (Needs explicit root-cause verification)",
    requiresClass: false,
  },
  {
    value: "INCONCLUSIVE",
    label: "Inconclusive Outcome (Excluded from training)",
    requiresClass: false,
  },
  {
    value: "PREVENTIVE_MAINTENANCE",
    label: "Preventive Maintenance (Excluded from training)",
    requiresClass: false,
  },
];

function ConfusionMatrixGrid({ title, matrix }) {
  if (!Array.isArray(matrix) || matrix.length !== 3) {
    return (
      <div className="p-4 rounded-xl bg-navy-950 border border-navy-800 text-xs text-slate-500">
        {title}: Matrix unavailable
      </div>
    );
  }
  const labels = ["Class 0", "Class 1", "Class 2"];
  return (
    <div className="p-4 rounded-xl bg-navy-950 border border-navy-800 space-y-2.5">
      <p className="text-xs font-semibold text-slate-200">{title}</p>
      <div className="overflow-x-auto">
        <table className="w-full text-[11px] text-center border-collapse">
          <thead>
            <tr className="text-slate-400">
              <th className="py-1 px-2 text-left">True \ Pred</th>
              {labels.map((l) => (
                <th key={l} className="py-1 px-2 font-medium">
                  {l}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.map((row, rIdx) => (
              <tr key={rIdx} className="border-t border-navy-800/80">
                <td className="py-1.5 px-2 text-left font-medium text-slate-300">{labels[rIdx]}</td>
                {row.map((val, cIdx) => (
                  <td
                    key={cIdx}
                    className={`py-1.5 px-2 tabular-nums font-semibold rounded ${
                      rIdx === cIdx
                        ? "bg-teal-500/15 text-teal-300"
                        : val > 0
                        ? "bg-amber-500/10 text-amber-300"
                        : "text-slate-500"
                    }`}
                  >
                    {val}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function ModelGovernancePage() {
  const { hasRole } = useAuth();
  const isAdmin = hasRole("ADMIN");

  const [tab, setTab] = useState("outcomes");
  const [overview, setOverview] = useState(null);
  const [outcomesData, setOutcomesData] = useState({
    outcomes: [],
    pending_completed_work_orders: [],
  });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const [retraining, setRetraining] = useState(false);
  const [includeSimulated, setIncludeSimulated] = useState(false);

  // Verify outcome modal
  const [verifyModal, setVerifyModal] = useState({
    open: false,
    wo: null,
    outcome_category: "CONFIRMED_FAILURE",
    verified_leakage_class: "2",
    label_verified: true,
    verification_notes: "",
  });
  const [verifyError, setVerifyError] = useState("");
  const [verifying, setVerifying] = useState(false);

  // Approve / Rollback modal
  const [actionModal, setActionModal] = useState({
    open: false,
    mode: "approve",
    version: "",
    notes: "",
  });
  const [acting, setActing] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, out] = await Promise.all([mlOpsApi.overview(), mlOpsApi.listOutcomes()]);
      setOverview(ov);
      setOutcomesData(out);
    } catch (err) {
      setError(err.message || "Failed to load ML governance data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useRealtimeRefresh(
    ["work_order.status_changed", "model.retrained", "model.promoted", "model.rolled_back"],
    loadAll
  );

  const activeModel = overview?.active_model;
  const readiness = overview?.readiness || {};
  const runs = overview?.training_runs || [];
  const versions = overview?.versions || [];

  const latestEvaluatedRun = useMemo(
    () => runs.find((r) => r.metrics && r.candidate_model_version) || runs[0] || null,
    [runs]
  );

  const handleOpenVerify = (wo) => {
    setVerifyError("");
    setVerifyModal({
      open: true,
      wo,
      outcome_category: "CONFIRMED_FAILURE",
      verified_leakage_class: "2",
      label_verified: true,
      verification_notes: "",
    });
  };

  const handleSubmitOutcome = async (e) => {
    e.preventDefault();
    if (!verifyModal.wo) return;
    setVerifyError("");
    if (!verifyModal.verification_notes.trim()) {
      setVerifyError("Engineering verification notes are required.");
      return;
    }

    const payload = {
      work_order_id: verifyModal.wo.id,
      outcome_category: verifyModal.outcome_category,
      verification_notes: verifyModal.verification_notes.trim(),
    };
    if (verifyModal.outcome_category === "CONFIRMED_FAILURE") {
      payload.verified_leakage_class = Number(verifyModal.verified_leakage_class);
      payload.label_verified = true;
    } else if (verifyModal.outcome_category === "CONFIRMED_NO_FAILURE") {
      payload.verified_leakage_class = 0;
      payload.label_verified = true;
    } else if (verifyModal.outcome_category === "CORRECTIVE_ACTION_PERFORMED") {
      payload.label_verified = Boolean(verifyModal.label_verified);
      if (verifyModal.label_verified) {
        payload.verified_leakage_class = Number(verifyModal.verified_leakage_class);
      }
    }

    setVerifying(true);
    try {
      const saved = await mlOpsApi.verifyOutcome(payload);
      setVerifyModal((prev) => ({ ...prev, open: false }));
      setNotice({
        tone: saved.eligible_for_training ? "success" : "warning",
        text: saved.eligible_for_training
          ? `Work Order #${saved.work_order_id} verified as Class ${saved.verified_leakage_class} (${saved.data_quality_status}). Eligible for controlled retraining.`
          : `Work Order #${saved.work_order_id} recorded (${saved.outcome_category}) and excluded from training: ${saved.exclusion_reason}`,
      });
      await loadAll();
    } catch (err) {
      setVerifyError(err.message || "Failed to save outcome verification.");
    } finally {
      setVerifying(false);
    }
  };

  const handleRetrain = async () => {
    setRetraining(true);
    setNotice(null);
    try {
      const res = await mlOpsApi.retrain({ include_simulated: includeSimulated });
      const run = res.training_run;
      setNotice({
        tone:
          run.status === "AWAITING_APPROVAL"
            ? "success"
            : run.status === "INSUFFICIENT_DATA"
            ? "warning"
            : "error",
        text: res.message,
      });
      await loadAll();
      setTab(run.metrics ? "comparison" : "retraining");
    } catch (err) {
      setNotice({ tone: "error", text: err.message || "Controlled retraining failed." });
    } finally {
      setRetraining(false);
    }
  };

  const handleConfirmModelAction = async (e) => {
    e.preventDefault();
    setActing(true);
    setNotice(null);
    try {
      if (actionModal.mode === "approve") {
        await mlOpsApi.approve(actionModal.version, actionModal.notes);
        setNotice({
          tone: "success",
          text: `Model ${actionModal.version} approved and promoted to active production.`,
        });
      } else if (actionModal.mode === "reject") {
        await mlOpsApi.reject(actionModal.version, actionModal.notes);
        setNotice({
          tone: "warning",
          text: `Candidate ${actionModal.version} marked rejected.`,
        });
      } else if (actionModal.mode === "rollback") {
        await mlOpsApi.rollback(actionModal.version, actionModal.notes);
        setNotice({
          tone: "warning",
          text: `Active model rolled back to ${actionModal.version}.`,
        });
      }
      setActionModal({ open: false, mode: "approve", version: "", notes: "" });
      await loadAll();
    } catch (err) {
      setNotice({ tone: "error", text: err.message || "Model action failed." });
      setActionModal((prev) => ({ ...prev, open: false }));
    } finally {
      setActing(false);
    }
  };

  const outcomeColumns = [
    {
      key: "work_order_id",
      label: "WO # / Asset",
      render: (r) => (
        <div>
          <p className="font-semibold text-slate-100 text-xs">
            WO #{r.work_order_id} · {r.asset_code || `Asset #${r.asset_id}`}
          </p>
          <p className="text-[11px] text-slate-400">{r.operating_group}</p>
        </div>
      ),
    },
    {
      key: "outcome_category",
      label: "Outcome",
      render: (r) => <StatusBadge value={r.outcome_category} />,
    },
    {
      key: "verified_leakage_class",
      label: "Label",
      render: (r) =>
        r.verified_leakage_class !== null && r.verified_leakage_class !== undefined ? (
          <span className="font-mono text-xs text-teal-300 font-semibold">
            Class {r.verified_leakage_class}
          </span>
        ) : (
          <span className="text-xs text-slate-500">Excluded (Null)</span>
        ),
    },
    {
      key: "data_quality_status",
      label: "Telemetry Quality",
      render: (r) => (
        <div className="space-y-1">
          <StatusBadge value={r.data_quality_status} />
          <p className="text-[11px] text-slate-400">
            {r.reading_count} readings · {r.distinct_sensor_count} ch
            {r.contains_simulated ? " · SIMULATED" : ""}
          </p>
        </div>
      ),
    },
    {
      key: "eligible_for_training",
      label: "Training Status",
      tdClassName: "whitespace-normal min-w-[200px]",
      render: (r) =>
        r.eligible_for_training ? (
          <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-300">
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
            <span>Eligible</span>
          </span>
        ) : (
          <div className="text-xs text-amber-300">
            <span className="font-medium">Excluded:</span>{" "}
            <span className="text-slate-300">{r.exclusion_reason || "Policy excluded"}</span>
          </div>
        ),
    },
    {
      key: "verified_at",
      label: "Verified By",
      render: (r) => (
        <div className="text-[11px] text-slate-400">
          <p className="text-slate-200">{r.verified_by_name || `User #${r.verified_by}`}</p>
          <p>{formatDateTime(r.verified_at)}</p>
        </div>
      ),
    },
  ];

  const versionColumns = [
    {
      key: "version",
      label: "Version",
      render: (r) => (
        <div className="flex items-center gap-2">
          <span className="font-mono font-semibold text-slate-100">{r.version}</span>
          {r.is_active ? (
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/40">
              ACTIVE
            </span>
          ) : null}
        </div>
      ),
    },
    {
      key: "status",
      label: "Status",
      render: (r) => <StatusBadge value={r.status} />,
    },
    {
      key: "dataset_version",
      label: "Dataset / Feature",
      render: (r) => (
        <div className="text-[11px]">
          <p className="font-mono text-slate-200">{r.dataset_version}</p>
          <p className="text-slate-400">{r.feature_version}</p>
        </div>
      ),
    },
    {
      key: "metrics",
      label: "Held-Out UCI Metrics",
      render: (r) => {
        const m = r.metrics?.uci_heldout;
        if (!m) return <span className="text-xs text-slate-500">—</span>;
        return (
          <div className="text-xs tabular-nums text-slate-200">
            <span>Acc {Number(m.accuracy).toFixed(4)}</span> ·{" "}
            <span>F1 {Number(m.macro_f1).toFixed(4)}</span> ·{" "}
            <span className="text-teal-300">SevRec {Number(m.severe_leakage_recall).toFixed(4)}</span>
          </div>
        );
      },
    },
    {
      key: "actions",
      label: "Governance Actions",
      render: (r) => {
        if (!isAdmin) {
          return <span className="text-[11px] text-slate-500">Admin required</span>;
        }
        if (r.is_active) {
          return <span className="text-xs text-emerald-300 font-medium">Serving predictions</span>;
        }
        if (r.status === "CANDIDATE") {
          return (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  setActionModal({
                    open: true,
                    mode: "approve",
                    version: r.version,
                    notes: "",
                  })
                }
                className="px-2.5 py-1 rounded-md bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 text-xs font-medium"
              >
                Approve & Promote
              </button>
              <button
                type="button"
                onClick={() =>
                  setActionModal({
                    open: true,
                    mode: "reject",
                    version: r.version,
                    notes: "",
                  })
                }
                className="px-2.5 py-1 rounded-md bg-red-500/15 hover:bg-red-500/25 border border-red-500/35 text-red-200 text-xs font-medium"
              >
                Reject
              </button>
            </div>
          );
        }
        if (r.status === "ARCHIVED" || r.status === "ROLLED_BACK") {
          return (
            <button
              type="button"
              onClick={() =>
                setActionModal({
                  open: true,
                  mode: "rollback",
                  version: r.version,
                  notes: "",
                })
              }
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/35 text-amber-200 text-xs font-medium"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Roll back to {r.version}</span>
            </button>
          );
        }
        return <span className="text-xs text-slate-500">Not promotable</span>;
      },
    },
  ];

  if (loading && !overview) {
    return <LoadingState message="Loading ML retraining governance & version registry..." />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            Controlled ML Retraining & Model Governance
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Verify maintenance outcomes cleanly, audit candidate metrics against held-out splits, and
            require explicit Admin approval before deployment.
          </p>
        </div>

        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {error ? <ErrorState message={error} onRetry={loadAll} /> : null}

      {notice ? (
        <div
          className={`p-3.5 rounded-xl border text-xs flex items-start gap-2.5 ${
            notice.tone === "success"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
              : notice.tone === "warning"
              ? "bg-amber-500/10 border-amber-500/30 text-amber-200"
              : "bg-red-500/10 border-red-500/30 text-red-200"
          }`}
        >
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span>{notice.text}</span>
        </div>
      ) : null}

      {/* Top 4 Governance KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <StatCard
          label="Active Production Model"
          value={activeModel?.version || "v1.0.0"}
          helper={`${activeModel?.model_family || "hist_gradient_boosting"} · ${
            activeModel?.feature_version || "features-v1.0-55sel"
          }`}
          icon={ShieldCheck}
          tone="healthy"
        />
        <StatCard
          label="Eligible Outcomes (Non-Sim)"
          value={`${readiness.eligible_non_simulated ?? 0} / ${readiness.min_recommended_outcomes ?? 6}`}
          helper={
            readiness.production_retraining_recommended
              ? "Sufficient verified non-simulated data"
              : "Insufficient real field outcomes"
          }
          icon={ClipboardCheck}
          tone={readiness.production_retraining_recommended ? "healthy" : "warning"}
        />
        <StatCard
          label="Eligible (Incl. Simulated)"
          value={readiness.eligible_including_simulated ?? 0}
          helper={`${readiness.total_verified_outcomes ?? 0} total outcome reviews logged`}
          icon={Database}
          tone="info"
        />
        <StatCard
          label="Training Runs"
          value={runs.length}
          helper={runs[0] ? `Latest: ${runs[0].status}` : "No retraining runs executed"}
          icon={GitBranch}
        />
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-navy-800 pb-3">
        {[
          { id: "outcomes", label: "1. Verified Maintenance Outcomes" },
          { id: "retraining", label: "2. Retraining & Readiness" },
          { id: "comparison", label: "3. Model Comparison, Approval & Rollback" },
        ].map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setTab(item.id)}
            className={`px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors ${
              tab === item.id
                ? "bg-teal-500/15 text-teal-300 border border-teal-500/35"
                : "bg-navy-900 text-slate-300 border border-navy-700 hover:bg-navy-800"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {/* Tab 1: Outcomes Verification */}
      {tab === "outcomes" ? (
        <div className="space-y-6">
          <div className="p-3.5 rounded-xl bg-navy-900 border border-navy-700 text-xs text-slate-300 flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
            <span>
              <strong>Strict Label Integrity Policy:</strong> Closing or completing a work order
              never automatically converts it into a positive or negative ML training sample. Only
              explicitly verified root-cause outcomes with valid pre-maintenance sensor telemetry
              become training candidates.
            </span>
          </div>

          <SectionCard
            title="Completed Work Orders Awaiting Outcome Verification"
            subtitle="Inspect technician notes & repair actions before assigning an engineering ML label"
            badge={`${outcomesData.pending_completed_work_orders.length} pending`}
          >
            {outcomesData.pending_completed_work_orders.length === 0 ? (
              <EmptyState
                title="No unverified completed work orders"
                description="Completed maintenance tasks will appear here for explicit ML outcome verification."
              />
            ) : (
              <div className="space-y-2.5">
                {outcomesData.pending_completed_work_orders.map((wo) => (
                  <div
                    key={wo.id}
                    className="p-3.5 rounded-xl bg-navy-950 border border-navy-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                  >
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-semibold text-slate-100">
                          Work Order #{wo.id} · {wo.asset_code || `Asset #${wo.asset_id}`}
                        </span>
                        <StatusBadge value={wo.status} />
                        <StatusBadge value={wo.priority} />
                      </div>
                      <p className="text-xs text-slate-300">{wo.title || wo.description}</p>
                      <p className="text-[11px] text-slate-400">
                        Completed {formatDateTime(wo.completed_at)} · Tech:{" "}
                        {wo.assigned_to_name || "Unassigned"}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleOpenVerify(wo)}
                      className="px-3.5 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs shrink-0 self-start sm:self-center"
                    >
                      Verify Outcome
                    </button>
                  </div>
                ))}
              </div>
            )}
          </SectionCard>

          <SectionCard
            title="Verified Maintenance Outcome Ledger"
            subtitle="Full eligibility audit across CONFIRMED_FAILURE, CONFIRMED_NO_FAILURE, INCONCLUSIVE, CORRECTIVE_ACTION_PERFORMED, and PREVENTIVE_MAINTENANCE"
          >
            <DataTable
              columns={outcomeColumns}
              rows={outcomesData.outcomes}
              loading={loading}
              emptyTitle="No verified maintenance outcomes yet"
              emptyDescription="Verify a completed work order above to capture its telemetry window and root-cause status."
            />
          </SectionCard>
        </div>
      ) : null}

      {/* Tab 2: Controlled Retraining & Readiness */}
      {tab === "retraining" ? (
        <div className="space-y-6">
          <SectionCard
            title="Retraining Readiness & Candidate Evaluation"
            subtitle="Operating-condition-grouped split prevents correlated cycle leakage between train and validation"
            icon={Layers}
            action={
              <button
                type="button"
                disabled={retraining}
                onClick={handleRetrain}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 disabled:opacity-50 text-navy-950 font-semibold text-xs"
              >
                <Play className="w-3.5 h-3.5" />
                <span>{retraining ? "Running Evaluation..." : "Trigger Controlled Retraining"}</span>
              </button>
            }
          >
            <div className="space-y-4">
              {!readiness.production_retraining_recommended ? (
                <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200 flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-semibold">
                      Retraining Not Recommended — Insufficient Verified Non-Simulated Data
                    </p>
                    <p className="text-amber-100/80 mt-0.5">
                      Found {readiness.eligible_non_simulated ?? 0} verified non-simulated outcomes
                      (minimum required: {readiness.min_recommended_outcomes ?? 6} across at least{" "}
                      {readiness.min_distinct_classes ?? 2} classes). Triggering retraining now logs
                      an auditable INSUFFICIENT_DATA assessment without replacing {activeModel?.version || "v1.0.0"}.
                    </p>
                  </div>
                </div>
              ) : null}

              <label className="flex items-start gap-2.5 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeSimulated}
                  onChange={(e) => setIncludeSimulated(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded border-navy-600 bg-navy-950 text-teal-500"
                />
                <span>
                  Include eligible outcomes from <strong>SIMULATED</strong> telemetry (Demo / staging
                  evaluation only — clearly tagged in run metadata and never misrepresented as real hardware)
                </span>
              </label>

              {latestEvaluatedRun?.validation_gates ? (
                <div className="pt-2 space-y-2">
                  <p className="text-xs font-semibold text-slate-300">
                    Latest Run Gate Audit ({latestEvaluatedRun.run_code} ·{" "}
                    <span className="text-teal-300">{latestEvaluatedRun.status}</span>)
                  </p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                    {latestEvaluatedRun.validation_gates.map((g) => (
                      <div
                        key={g.gate}
                        className={`p-3 rounded-lg border text-xs flex items-start gap-2 ${
                          g.passed
                            ? "bg-emerald-500/5 border-emerald-500/25 text-emerald-200"
                            : "bg-red-500/5 border-red-500/25 text-red-200"
                        }`}
                      >
                        {g.passed ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                        ) : (
                          <XCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
                        )}
                        <div>
                          <p className="font-mono font-semibold">{g.gate}</p>
                          <p className="text-slate-300 mt-0.5">{g.detail}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          </SectionCard>

          <SectionCard title="Retraining Run History" subtitle="Every retraining attempt, candidate version, and dataset hash is audited">
            {runs.length === 0 ? (
              <EmptyState
                title="No training runs executed yet"
                description="Trigger controlled retraining above to inspect data readiness and candidate evaluation."
              />
            ) : (
              <DataTable
                columns={[
                  {
                    key: "run_code",
                    label: "Run Code",
                    render: (r) => <span className="font-mono text-xs text-slate-100">{r.run_code}</span>,
                  },
                  {
                    key: "status",
                    label: "Status",
                    render: (r) => <StatusBadge value={r.status} />,
                  },
                  {
                    key: "candidate_model_version",
                    label: "Base → Candidate",
                    render: (r) => (
                      <span className="font-mono text-xs text-slate-200">
                        {r.base_model_version} → {r.candidate_model_version || "None"}
                      </span>
                    ),
                  },
                  {
                    key: "dataset_version",
                    label: "Dataset Version",
                    render: (r) => <span className="font-mono text-[11px] text-slate-300">{r.dataset_version}</span>,
                  },
                  {
                    key: "created_at",
                    label: "Timestamp",
                    render: (r) => <span className="text-xs text-slate-400">{formatDateTime(r.created_at)}</span>,
                  },
                ]}
                rows={runs}
              />
            )}
          </SectionCard>
        </div>
      ) : null}

      {/* Tab 3: Comparison, Approval & Rollback */}
      {tab === "comparison" ? (
        <div className="space-y-6">
          <SectionCard
            title="Model Version Registry & Lifecycle Controls"
            subtitle="Candidates never replace the active production model automatically; explicit ADMIN approval is required"
          >
            <DataTable
              columns={versionColumns}
              rows={versions}
              loading={loading}
              emptyTitle="No registered models"
            />
          </SectionCard>

          {latestEvaluatedRun?.metrics ? (
            <SectionCard
              title={`Held-Out Evaluation Comparison (${latestEvaluatedRun.base_model_version} vs ${latestEvaluatedRun.candidate_model_version})`}
              subtitle={`Dataset: ${latestEvaluatedRun.dataset_version} · Split: ${latestEvaluatedRun.split_strategy}`}
            >
              <div className="space-y-5">
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead>
                      <tr className="border-b border-navy-800 text-slate-400 uppercase text-[11px]">
                        <th className="py-2 pr-4">Metric (Held-Out UCI Test)</th>
                        <th className="py-2 pr-4">Active ({latestEvaluatedRun.base_model_version})</th>
                        <th className="py-2 pr-4">
                          Candidate ({latestEvaluatedRun.candidate_model_version})
                        </th>
                        <th className="py-2">Delta</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-navy-800/80 text-slate-200 tabular-nums">
                      {[
                        ["Accuracy", "accuracy"],
                        ["Macro F1", "macro_f1"],
                        ["Severe Leakage Recall (Class 2)", "severe_leakage_recall"],
                        ["Class 0 Precision", "precision_class_0"],
                        ["Class 0 Recall", "recall_class_0"],
                        ["Class 1 Precision", "precision_class_1"],
                        ["Class 1 Recall", "recall_class_1"],
                        ["Class 2 Precision", "precision_class_2"],
                        ["Class 2 Recall", "recall_class_2"],
                      ].map(([label, key]) => {
                        const baseVal = Number(latestEvaluatedRun.metrics.baseline.uci_heldout?.[key] ?? 0);
                        const candVal = Number(latestEvaluatedRun.metrics.candidate.uci_heldout?.[key] ?? 0);
                        const delta = candVal - baseVal;
                        return (
                          <tr key={key}>
                            <td className="py-2 pr-4 font-medium">{label}</td>
                            <td className="py-2 pr-4">{baseVal.toFixed(4)}</td>
                            <td className="py-2 pr-4 font-semibold text-teal-300">
                              {candVal.toFixed(4)}
                            </td>
                            <td
                              className={`py-2 font-semibold ${
                                delta > 0
                                  ? "text-emerald-300"
                                  : delta < 0
                                  ? "text-amber-300"
                                  : "text-slate-400"
                              }`}
                            >
                              {delta >= 0 ? "+" : ""}
                              {delta.toFixed(4)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <ConfusionMatrixGrid
                    title={`Active Baseline (${latestEvaluatedRun.base_model_version}) Held-Out Matrix`}
                    matrix={latestEvaluatedRun.metrics.baseline.uci_heldout?.confusion_matrix}
                  />
                  <ConfusionMatrixGrid
                    title={`Candidate (${latestEvaluatedRun.candidate_model_version}) Held-Out Matrix`}
                    matrix={latestEvaluatedRun.metrics.candidate.uci_heldout?.confusion_matrix}
                  />
                </div>
              </div>
            </SectionCard>
          ) : null}
        </div>
      ) : null}

      {/* Verify Outcome Modal */}
      <Modal
        open={verifyModal.open}
        title={`Verify Outcome — Work Order #${verifyModal.wo?.id ?? ""}`}
        onClose={() => {
          if (!verifying) setVerifyModal((prev) => ({ ...prev, open: false }));
        }}
      >
        <form onSubmit={handleSubmitOutcome} className="space-y-4">
          {verifyError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-200">
              {verifyError}
            </div>
          ) : null}

          <div>
            <label className="block text-xs text-slate-300 mb-1">Outcome Category *</label>
            <select
              value={verifyModal.outcome_category}
              onChange={(e) =>
                setVerifyModal((prev) => ({ ...prev, outcome_category: e.target.value }))
              }
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-xs text-slate-100"
            >
              {OUTCOME_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>

          {(verifyModal.outcome_category === "CONFIRMED_FAILURE" ||
            verifyModal.outcome_category === "CORRECTIVE_ACTION_PERFORMED") ? (
            <>
              {verifyModal.outcome_category === "CORRECTIVE_ACTION_PERFORMED" ? (
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={verifyModal.label_verified}
                    onChange={(e) =>
                      setVerifyModal((prev) => ({ ...prev, label_verified: e.target.checked }))
                    }
                    className="h-4 w-4 rounded border-navy-600 bg-navy-950 text-teal-500"
                  />
                  <span>Explicitly confirm physical root-cause leakage class for ML training</span>
                </label>
              ) : null}

              {(verifyModal.outcome_category === "CONFIRMED_FAILURE" ||
                verifyModal.label_verified) ? (
                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Verified Pump Leakage Class *
                  </label>
                  <select
                    value={verifyModal.verified_leakage_class}
                    onChange={(e) =>
                      setVerifyModal((prev) => ({
                        ...prev,
                        verified_leakage_class: e.target.value,
                      }))
                    }
                    className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-xs text-slate-100"
                  >
                    {verifyModal.outcome_category === "CORRECTIVE_ACTION_PERFORMED" ? (
                      <option value="0">0 — No Leakage Confirmed</option>
                    ) : null}
                    <option value="1">1 — Weak Internal Pump Leakage</option>
                    <option value="2">2 — Severe Internal Pump Leakage</option>
                  </select>
                </div>
              ) : null}
            </>
          ) : null}

          <div>
            <label className="block text-xs text-slate-300 mb-1">
              Engineering Verification Notes *
            </label>
            <textarea
              rows={3}
              required
              value={verifyModal.verification_notes}
              onChange={(e) =>
                setVerifyModal((prev) => ({ ...prev, verification_notes: e.target.value }))
              }
              placeholder="Document physical inspection findings, seal/wear evidence, and why this label is verified or excluded..."
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-xs text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={verifying}
              onClick={() => setVerifyModal((prev) => ({ ...prev, open: false }))}
              className="px-4 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={verifying}
              className="px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs"
            >
              {verifying ? "Saving Verification..." : "Save Verified Outcome"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Approve / Reject / Rollback Confirmation Modal */}
      <Modal
        open={actionModal.open}
        title={
          actionModal.mode === "approve"
            ? `Approve & Promote ${actionModal.version}`
            : actionModal.mode === "reject"
            ? `Reject Candidate ${actionModal.version}`
            : `Roll Back Active Model to ${actionModal.version}`
        }
        onClose={() => {
          if (!acting) setActionModal((prev) => ({ ...prev, open: false }));
        }}
      >
        <form onSubmit={handleConfirmModelAction} className="space-y-4">
          <p className="text-xs text-slate-300">
            {actionModal.mode === "approve"
              ? `Promoting ${actionModal.version} immediately updates live inference across AEGIS while keeping ${activeModel?.version} preserved for rollback.`
              : actionModal.mode === "rollback"
              ? `Rolling back switches active production inference back to ${actionModal.version} and clears model caches.`
              : `Rejecting ${actionModal.version} permanently prevents it from promotion.`}
          </p>
          <div>
            <label className="block text-xs text-slate-300 mb-1">Audit Notes (Optional)</label>
            <textarea
              rows={2}
              value={actionModal.notes}
              onChange={(e) => setActionModal((prev) => ({ ...prev, notes: e.target.value }))}
              placeholder="Reason for promotion or rollback decision..."
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-xs text-slate-100"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={acting}
              onClick={() => setActionModal((prev) => ({ ...prev, open: false }))}
              className="px-4 py-2 rounded-lg bg-navy-800 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={acting}
              className={`px-4 py-2 rounded-lg font-semibold text-xs ${
                actionModal.mode === "reject"
                  ? "bg-red-500 hover:bg-red-400 text-white"
                  : actionModal.mode === "rollback"
                  ? "bg-amber-500 hover:bg-amber-400 text-navy-950"
                  : "bg-emerald-500 hover:bg-emerald-400 text-navy-950"
              }`}
            >
              {acting ? "Processing..." : "Confirm"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
