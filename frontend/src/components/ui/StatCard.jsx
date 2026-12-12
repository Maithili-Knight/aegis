export default function StatCard({ label, value, helper, icon: Icon, tone = "default" }) {
  const toneBorder = {
    default: "border-navy-700",
    healthy: "border-emerald-500/30",
    warning: "border-amber-500/30",
    critical: "border-red-500/30",
  }[tone];

  const toneValue = {
    default: "text-slate-100",
    healthy: "text-teal-300",
    warning: "text-amber-300",
    critical: "text-red-400",
  }[tone];

  return (
    <div className={`bg-navy-900 border ${toneBorder} rounded-xl p-5`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p>
          <p className={`text-2xl font-semibold mt-2 tabular-nums ${toneValue}`}>{value}</p>
          {helper ? <p className="text-xs text-slate-400 mt-1">{helper}</p> : null}
        </div>
        {Icon ? (
          <div className="p-2.5 rounded-lg bg-navy-800 border border-navy-700 text-teal-400">
            <Icon className="w-5 h-5" />
          </div>
        ) : null}
      </div>
    </div>
  );
}
