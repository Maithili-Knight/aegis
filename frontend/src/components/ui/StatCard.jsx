export default function StatCard({ label, value, helper, icon: Icon, tone = "default" }) {
  const toneBorder = {
    default: "border-navy-700/90",
    healthy: "border-emerald-500/35",
    warning: "border-amber-500/35",
    critical: "border-red-500/35",
    info: "border-sky-500/35",
  }[tone] || "border-navy-700/90";

  const toneValue = {
    default: "text-slate-100",
    healthy: "text-emerald-300",
    warning: "text-amber-300",
    critical: "text-red-400",
    info: "text-sky-300",
  }[tone] || "text-slate-100";

  const toneIcon = {
    default: "bg-navy-800 border-navy-700 text-teal-400",
    healthy: "bg-emerald-500/10 border-emerald-500/30 text-emerald-300",
    warning: "bg-amber-500/10 border-amber-500/30 text-amber-300",
    critical: "bg-red-500/10 border-red-500/30 text-red-400",
    info: "bg-sky-500/10 border-sky-500/30 text-sky-300",
  }[tone] || "bg-navy-800 border-navy-700 text-teal-400";

  return (
    <div
      className={`bg-navy-900 border ${toneBorder} rounded-xl p-4 sm:p-5 transition-colors hover:border-navy-600`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 leading-snug">
            {label}
          </p>
          <p className={`text-2xl font-bold mt-2 tabular-nums leading-none ${toneValue}`}>
            {value}
          </p>
          {helper ? (
            <p className="text-xs text-slate-400 mt-2 leading-snug">{helper}</p>
          ) : null}
        </div>
        {Icon ? (
          <div className={`p-2 rounded-lg border shrink-0 ${toneIcon}`}>
            <Icon className="w-4 h-4" />
          </div>
        ) : null}
      </div>
    </div>
  );
}
