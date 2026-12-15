import { Check, PauseCircle, XCircle } from "lucide-react";

const CORE_STEPS = ["OPEN", "ASSIGNED", "IN_PROGRESS", "COMPLETED"];

export default function LifecycleStepper({ status, compact = false }) {
  const normalized = String(status || "OPEN").toUpperCase();
  const isCancelled = normalized === "CANCELLED";
  const isOnHold = normalized === "ON_HOLD";

  const activeIdx = isOnHold
    ? 2
    : isCancelled
    ? -1
    : CORE_STEPS.indexOf(normalized);

  if (compact) {
    const pct = isCancelled
      ? 100
      : isOnHold
      ? 60
      : Math.max(15, ((activeIdx + 1) / CORE_STEPS.length) * 100);
    const barColor = isCancelled
      ? "bg-slate-500"
      : isOnHold
      ? "bg-amber-400"
      : normalized === "COMPLETED"
      ? "bg-emerald-400"
      : "bg-teal-400";
    return (
      <div className="w-24">
        <div className="h-1.5 rounded-full bg-navy-800 overflow-hidden">
          <div className={`h-full ${barColor}`} style={{ width: `${pct}%` }} />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {CORE_STEPS.map((step, idx) => {
          const isCompleted =
            !isCancelled && (normalized === "COMPLETED" || idx < activeIdx);
          const isCurrent =
            !isCancelled && idx === activeIdx && normalized !== "COMPLETED";

          return (
            <div key={step} className="flex items-center gap-2 flex-1 min-w-[115px]">
              <div
                className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-medium w-full ${
                  isCompleted
                    ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200"
                    : isCurrent
                    ? isOnHold && step === "IN_PROGRESS"
                      ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                      : "bg-teal-500/15 border-teal-500/40 text-teal-200"
                    : "bg-navy-950 border-navy-800 text-slate-500"
                }`}
              >
                <span
                  className={`w-5 h-5 rounded-full flex items-center justify-center text-[11px] font-bold shrink-0 ${
                    isCompleted
                      ? "bg-emerald-500/25 text-emerald-200"
                      : isCurrent
                      ? isOnHold && step === "IN_PROGRESS"
                        ? "bg-amber-500/25 text-amber-200"
                        : "bg-teal-500/25 text-teal-200"
                      : "bg-navy-800 text-slate-500"
                  }`}
                >
                  {isCompleted ? (
                    <Check className="w-3 h-3" />
                  ) : isOnHold && step === "IN_PROGRESS" ? (
                    <PauseCircle className="w-3.5 h-3.5" />
                  ) : (
                    idx + 1
                  )}
                </span>
                <span className="truncate">
                  {isOnHold && step === "IN_PROGRESS" ? "ON HOLD" : step.replace(/_/g, " ")}
                </span>
              </div>
              {idx < CORE_STEPS.length - 1 ? (
                <div className="hidden sm:block w-3 h-px bg-navy-700 shrink-0" />
              ) : null}
            </div>
          );
        })}

        {isCancelled ? (
          <div className="flex items-center gap-1.5 px-3 py-2 rounded-lg border bg-red-500/10 border-red-500/30 text-red-200 text-xs font-medium">
            <XCircle className="w-3.5 h-3.5 text-red-400" />
            <span>CANCELLED</span>
          </div>
        ) : null}
      </div>
    </div>
  );
}
