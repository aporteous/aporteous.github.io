import { notFound } from "next/navigation";
import { FunnelChart } from "@/components/FunnelChart";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import type { Report } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function RunPage({ params }: { params: Promise<{ runId: string }> }) {
  const { runId } = await params;
  const run = await api.run(runId).catch((e: unknown) => {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  });
  const scores = await api.scores(runId);
  const report: Report | null = run.status === "succeeded" ? await api.report(runId).catch(() => null) : null;

  return (
    <section className="space-y-8">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Run {run.id.slice(0, 8)}</h1>
        <StatusBadge status={run.status} />
      </div>
      {run.status === "queued" || run.status === "running" ? (
        <p className="text-sm text-slate-500">In progress — refresh to update.</p>
      ) : null}
      {run.error && <pre className="overflow-x-auto rounded bg-rose-50 p-3 text-xs text-rose-800 dark:bg-rose-950 dark:text-rose-200">{run.error}</pre>}

      {report && (
        <article className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-lg font-semibold">{report.title}</h2>
          {report.summary && <p className="mt-2 text-slate-700 dark:text-slate-300">{report.summary}</p>}
          {report.content.executive_summary && (
            <div className="mt-4 grid gap-6 sm:grid-cols-2">
              <div>
                <h3 className="mb-2 text-sm font-medium">Top issues</h3>
                <ul className="list-disc space-y-1 pl-5 text-sm">
                  {report.content.executive_summary.top_issues.map((x) => <li key={x}>{x}</li>)}
                </ul>
              </div>
              <div>
                <h3 className="mb-2 text-sm font-medium">Recommendations</h3>
                <ul className="list-disc space-y-1 pl-5 text-sm">
                  {report.content.executive_summary.recommendations.map((x) => <li key={x}>{x}</li>)}
                </ul>
              </div>
            </div>
          )}
        </article>
      )}

      {scores.length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <FunnelChart scores={scores} />
        </div>
      )}
      <p className="text-xs text-slate-400">
        Stages: {run.stages.join(" → ")} · Cost ${Number(run.total_cost_usd).toFixed(4)}
      </p>
    </section>
  );
}
