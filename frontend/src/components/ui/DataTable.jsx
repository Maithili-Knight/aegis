import { EmptyState, ErrorState, LoadingState } from "./States";

export default function DataTable({
  columns,
  rows,
  keyField = "id",
  loading = false,
  error = null,
  onRetry,
  emptyTitle = "No records found",
  emptyDescription = "No entries match the current criteria.",
  onRowClick,
  compact = false,
}) {
  if (loading) {
    return (
      <div className="bg-navy-900 border border-navy-700 rounded-xl">
        <LoadingState />
      </div>
    );
  }

  if (error) {
    return <ErrorState message={error} onRetry={onRetry} />;
  }

  if (!rows || rows.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} />;
  }

  const cellPadding = compact ? "px-3 py-3" : "px-4 py-3";

  return (
    <div className="bg-navy-900 border border-navy-700 rounded-xl overflow-hidden">
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-navy-700 text-sm">
          <thead className="bg-navy-800/80">
            <tr>
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={`${cellPadding} text-left text-xs font-semibold uppercase tracking-wider text-slate-400 ${
                    col.thClassName || "whitespace-nowrap"
                  }`}
                >
                  {col.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-navy-800">
            {rows.map((row) => (
              <tr
                key={row[keyField]}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={
                  onRowClick
                    ? "hover:bg-navy-800/60 cursor-pointer transition-colors"
                    : "hover:bg-navy-800/30"
                }
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className={`${cellPadding} text-slate-200 align-top ${
                      col.tdClassName || "whitespace-nowrap"
                    }`}
                  >
                    {col.render ? col.render(row) : row[col.key] ?? "—"}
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
