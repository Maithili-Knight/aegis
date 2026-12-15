export default function SectionCard({
  id,
  title,
  subtitle,
  icon: Icon,
  badge,
  action,
  children,
  className = "",
}) {
  return (
    <section
      id={id}
      className={`bg-navy-900 border border-navy-700/90 rounded-xl overflow-hidden ${className}`}
    >
      {title || action ? (
        <div className="px-5 py-3.5 border-b border-navy-800 bg-navy-900/60 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-start gap-2.5 min-w-0">
            {Icon ? (
              <div className="w-7 h-7 rounded-lg bg-navy-800 border border-navy-700 flex items-center justify-center text-teal-400 shrink-0 mt-0.5">
                <Icon className="w-4 h-4" />
              </div>
            ) : null}
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
                {badge}
              </div>
              {subtitle ? (
                <p className="text-xs text-slate-400 mt-0.5">{subtitle}</p>
              ) : null}
            </div>
          </div>
          {action ? <div className="shrink-0 flex items-center gap-2">{action}</div> : null}
        </div>
      ) : null}
      <div className="p-5">{children}</div>
    </section>
  );
}
