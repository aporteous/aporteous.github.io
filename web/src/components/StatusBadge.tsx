import type { RunStatus } from "@/lib/types";

const STYLES: Record<RunStatus, string> = {
  queued: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  running: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  succeeded: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  failed: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300",
  cancelled: "bg-slate-200 text-slate-500 dark:bg-slate-800",
};

export function StatusBadge({ status }: { status: RunStatus }) {
  return <span className={`rounded px-2 py-0.5 text-xs font-medium ${STYLES[status]}`}>{status}</span>;
}
