import Link from "next/link";
import { notFound } from "next/navigation";
import { FunnelChart } from "@/components/FunnelChart";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import { startRun } from "./actions";

export const dynamic = "force-dynamic";

export default async function BrandPage({ params }: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await params;
  const brand = await api.brand(brandId).catch((e: unknown) => {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  });
  const runs = await api.runs(brandId);
  const latest = runs.find((r) => r.status === "succeeded");
  const scores = latest ? await api.scores(latest.id) : [];
  const overall = scores.find((s) => s.dimension === "overall");

  return (
    <section className="space-y-8">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold">{brand.name}</h1>
          <p className="text-slate-500">{brand.primary_domain}</p>
        </div>
        <form action={startRun.bind(null, brand.id)}>
          <button className="rounded bg-brand px-4 py-2 text-sm font-medium text-white hover:opacity-90">
            Start full run
          </button>
        </form>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-baseline justify-between">
          <h2 className="font-medium">Agent funnel</h2>
          <span className="text-sm text-slate-500">
            Overall{" "}
            <span className="font-mono text-lg text-slate-900 dark:text-slate-100">
              {overall ? overall.value.toFixed(0) : "—"}
            </span>
            /100
          </span>
        </div>
        {latest ? <FunnelChart scores={scores} /> : <p className="text-sm text-slate-500">No completed runs yet.</p>}
      </div>

      <div>
        <h2 className="mb-3 font-medium">Runs</h2>
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-900">
          {runs.length === 0 && <li className="p-4 text-sm text-slate-500">No runs yet.</li>}
          {runs.map((r) => (
            <li key={r.id}>
              <Link href={`/runs/${r.id}`} className="flex items-center justify-between p-4 text-sm hover:bg-slate-50 dark:hover:bg-slate-800">
                <span className="font-mono text-xs">{r.id.slice(0, 8)}</span>
                <span className="text-slate-500">{new Date(r.created_at).toLocaleString("en-GB")}</span>
                <span className="font-mono text-xs text-slate-500">${Number(r.total_cost_usd).toFixed(4)}</span>
                <StatusBadge status={r.status} />
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
