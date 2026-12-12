import { AlertTriangle, Inbox, Loader2 } from "lucide-react";

export function LoadingState({ message = "Loading data..." }) {
  return (
    <div className="flex flex-col items-center justify-center py-12 px-4 text-slate-400">
      <Loader2 className="w-7 h-7 animate-spin text-teal-400 mb-3" />
      <p className="text-sm">{message}</p>
    </div>
  );
}

export function EmptyState({ title = "No records found", description, action }) {
  return (
    <div className="flex flex-col items-center justify-center py-12 px-4 text-center border border-dashed border-navy-700 rounded-xl bg-navy-900/40">
      <Inbox className="w-9 h-9 text-slate-500 mb-3" />
      <h3 className="text-sm font-medium text-slate-200">{title}</h3>
      {description ? <p className="text-xs text-slate-400 mt-1 max-w-md">{description}</p> : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ message = "Failed to load data.", onRetry }) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-200">
      <div className="flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
        <div>
          <p className="text-sm font-medium">Request Error</p>
          <p className="text-xs text-red-200/80 mt-0.5">{message}</p>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="px-3 py-1.5 text-xs font-medium rounded-lg bg-red-500/20 hover:bg-red-500/30 border border-red-400/30 text-red-100 self-start sm:self-auto"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}
