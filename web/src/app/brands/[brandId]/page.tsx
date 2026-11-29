import Link from "next/link";
import { notFound } from "next/navigation";
import { CompetitorsPanel } from "@/components/CompetitorsPanel";
import { FunnelChart } from "@/components/FunnelChart";
import { ProfilePanel } from "@/components/ProfilePanel";
import { StatusBadge } from "@/components/StatusBadge";
import { ApiError, api } from "@/lib/api";
import { reingest, startRun } from "./actions";

export const dynamic = "force-dynamic";

export default async function BrandPage({ params }: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await params;
  const brand = await api.brand(brandId).catch((e: unknown) => {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  });
  const [runs, profile, ingestions, competitors] = await Promise.all([
    api.runs(brandId),
    api.profile(brandId),
    api.ingestions(brandId),
    api.competitors(brandId),
  ]);
  const ingestion = ingestions[0];
  const latest = runs.find((r) => r.status === "succeeded");
  const scores = latest ? await api.scores(latest.id) : [];
  const overall = scores.find((s) => s.dimension === "overall");

  return (
    <section className="space-y-8">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-semibold">{brand.name}</h1>
          <p className="text-slate-500">
            {brand.root_url ?? brand.primary_domain}
            {(brand.country || brand.language) && ` · ${[brand.country, brand.language].filter(Boolean).join(" / ")}`}
          </p>
        </div>
        <div className="flex gap-2">
          <form action={reingest.bind(null, brand.id)}>
            <button className="rounded border border-slate-300 px-4 py-2 text-sm hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800">
              Re-crawl site
            </button>
          </form>
          <form action={startRun.bind(null, brand.id)}>
            <button className="rounded bg-brand px-4 py-2 text-sm font-medium text-white hover:opacity-90">
              Start full run
            </button>
          </form>
        </div>
      </div>

      {ingestion && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-4 text-sm dark:border-slate-800 dark:bg-slate-900">
          <span className="font-medium">Site ingestion</span>
          <StatusBadge status={ingestion.status} />
          {ingestion.stats.pages_ok !== undefined && <span>{ingestion.stats.pages_ok} pages</span>}
          {!!ingestion.stats.js_dependent_pages && (
            <span className="text-amber-700 dark:text-amber-400">
              {ingestion.stats.js_dependent_pages} pages only show key content after JavaScript runs
            </span>
          )}
          {ingestion.site.ai_agents_allowed &&
            Object.entries(ingestion.site.ai_agents_allowed)
              .filter(([, ok]) => !ok)
              .map(([ua]) => (
                <span key={ua} className="text-rose-700 dark:text-rose-400">
                  robots.txt blocks {ua}
                </span>
              ))}
          {ingestion.error && <span className="text-rose-700 dark:text-rose-400">{ingestion.error}</span>}
          {(ingestion.status === "queued" || ingestion.status === "running") && (
            <span className="text-slate-500">Refresh to update.</span>
          )}
        </div>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[3fr_2fr]">
        <section className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 font-medium">Proposition profile</h2>
          {profile ? (
            <ProfilePanel profile={profile} />
          ) : (
            <p className="text-sm text-slate-500">No profile yet — it appears once ingestion finishes.</p>
          )}
        </section>
        <section className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-4 font-medium">Competitors</h2>
          <CompetitorsPanel brandId={brand.id} competitors={competitors} />
        </section>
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
