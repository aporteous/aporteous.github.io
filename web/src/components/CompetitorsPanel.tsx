import { addCompetitor, editCompetitor, setCompetitorStatus } from "@/app/brands/[brandId]/actions";
import type { Competitor } from "@/lib/types";

const input =
  "rounded border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-700 dark:bg-slate-950";
const btn = "rounded px-2 py-1 text-xs font-medium";

const BADGE: Record<Competitor["status"], string> = {
  suggested: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  confirmed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  rejected: "bg-slate-200 text-slate-500 dark:bg-slate-800",
};

/** Suggested competitors (from competitor_finder) are reviewed here: confirm, edit or reject. */
export function CompetitorsPanel({ brandId, competitors }: { brandId: string; competitors: Competitor[] }) {
  const order = { suggested: 0, confirmed: 1, rejected: 2 };
  const sorted = [...competitors].sort((a, b) => order[a.status] - order[b.status] || a.name.localeCompare(b.name));
  const pending = competitors.filter((c) => c.status === "suggested").length;
  return (
    <div className="space-y-3">
      {pending > 0 && (
        <p className="text-sm text-slate-500">
          {pending} suggested competitor{pending === 1 ? "" : "s"} to review. Only confirmed and suggested ones are
          used in share-of-voice scoring.
        </p>
      )}
      <ul className="divide-y divide-slate-200 dark:divide-slate-800">
        {sorted.map((c) => (
          <li key={c.id} className={`py-3 ${c.status === "rejected" ? "opacity-60" : ""}`}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{c.name}</span>
              {c.domain && <span className="text-sm text-slate-500">{c.domain}</span>}
              <span className={`rounded px-2 py-0.5 text-xs ${BADGE[c.status]}`}>{c.status}</span>
              {c.confidence !== null && <span className="text-xs text-slate-400">{Math.round(c.confidence * 100)}%</span>}
              <span className="ml-auto flex gap-1">
                {c.status !== "confirmed" && (
                  <form action={setCompetitorStatus.bind(null, brandId, c.id, "confirmed")}>
                    <button className={`${btn} bg-emerald-600 text-white`}>Confirm</button>
                  </form>
                )}
                {c.status !== "rejected" && (
                  <form action={setCompetitorStatus.bind(null, brandId, c.id, "rejected")}>
                    <button className={`${btn} bg-slate-200 dark:bg-slate-800`}>Reject</button>
                  </form>
                )}
              </span>
            </div>
            {c.rationale && <p className="mt-1 text-sm text-slate-500">{c.rationale}</p>}
            <details className="mt-1">
              <summary className="cursor-pointer text-xs text-slate-400">Edit</summary>
              <form action={editCompetitor.bind(null, brandId, c.id)} className="mt-2 flex flex-wrap gap-2">
                <input name="name" defaultValue={c.name} className={input} aria-label="Name" />
                <input name="domain" defaultValue={c.domain ?? ""} placeholder="domain.com" className={input} aria-label="Domain" />
                <button className={`${btn} bg-brand text-white`}>Save & confirm</button>
              </form>
            </details>
          </li>
        ))}
      </ul>
      <form action={addCompetitor.bind(null, brandId)} className="flex flex-wrap gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
        <input name="name" placeholder="Add a competitor" className={input} aria-label="Competitor name" />
        <input name="domain" placeholder="domain.com" className={input} aria-label="Competitor domain" />
        <button className={`${btn} bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900`}>Add</button>
      </form>
    </div>
  );
}
