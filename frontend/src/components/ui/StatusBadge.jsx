const BADGE_STYLES = {
  OPERATIONAL: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  NO_LEAKAGE: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  NORMAL: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  VALID: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  LOW: "bg-teal-500/15 text-teal-300 border-teal-500/30",
  OPEN: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  ACKNOWLEDGED: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  MEDIUM: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  WARNING: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  WEAK_LEAKAGE: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  PARTIAL_IMPUTED: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  STALE_DATA: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  UNDER_MAINTENANCE: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  IN_PROGRESS: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  HIGH: "bg-orange-500/15 text-orange-300 border-orange-500/30",
  ML_BEHAVIORAL_ANOMALY: "bg-orange-500/15 text-orange-300 border-orange-500/30",
  CRITICAL: "bg-red-500/15 text-red-300 border-red-500/30",
  SEVERE_LEAKAGE: "bg-red-500/15 text-red-300 border-red-500/30",
  DECOMMISSIONED: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  COMPLETED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  RESOLVED: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  ADMIN: "bg-teal-500/15 text-teal-300 border-teal-500/30",
  MAINTENANCE_MANAGER: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  TECHNICIAN: "bg-slate-500/20 text-slate-200 border-slate-500/30",
};

export default function StatusBadge({ value }) {
  const key = String(value || "UNKNOWN").toUpperCase();
  const style = BADGE_STYLES[key] || "bg-slate-700/40 text-slate-300 border-slate-600";
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${style}`}
    >
      {key.replace(/_/g, " ")}
    </span>
  );
}
