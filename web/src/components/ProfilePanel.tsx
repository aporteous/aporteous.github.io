import { FACT_LISTS, type CitedFact, type FactList, type Profile } from "@/lib/types";

const LABELS: Record<FactList, string> = {
  value_propositions: "Value propositions",
  target_segments: "Target segments",
  differentiators: "Differentiators",
  products_and_services: "Products & services",
  pricing: "Pricing",
  delivery: "Delivery",
  returns: "Returns",
  loyalty: "Loyalty",
  locations: "Locations",
  proof_points: "Proof points",
  primary_actions: "Primary actions",
};

function Sources({ fact }: { fact: CitedFact }) {
  return (
    <span className="ml-1 space-x-1 align-super text-[10px]">
      {fact.source_urls.map((url, i) => (
        <a
          key={url}
          href={url}
          target="_blank"
          rel="noreferrer"
          title={fact.quote ? `“${fact.quote}” — ${url}` : url}
          className="text-brand hover:underline"
        >
          [{i + 1}]
        </a>
      ))}
    </span>
  );
}

/** The extracted proposition; every fact links to the page(s) it was taken from. */
export function ProfilePanel({ profile }: { profile: Profile }) {
  const d = profile.data;
  const report = profile.citation_report;
  return (
    <div className="space-y-4">
      {d.summary && (
        <p className="text-slate-700 dark:text-slate-300">
          {d.summary.value}
          <Sources fact={d.summary} />
        </p>
      )}
      <dl className="grid gap-4 sm:grid-cols-2">
        {FACT_LISTS.filter((k) => d[k].length > 0).map((k) => (
          <div key={k}>
            <dt className="mb-1 text-xs font-medium uppercase tracking-wide text-slate-500">{LABELS[k]}</dt>
            <dd>
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {d[k].map((f) => (
                  <li key={f.value}>
                    {f.value}
                    <Sources fact={f} />
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
      {d.gaps.length > 0 && (
        <div className="rounded border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200">
          <div className="mb-1 font-medium">Not found on the site</div>
          <ul className="list-disc pl-5">{d.gaps.map((g) => <li key={g}>{g}</li>)}</ul>
        </div>
      )}
      <p className="text-xs text-slate-400">
        Version {profile.version} · {report.facts_kept ?? "?"} of {report.facts_total ?? "?"} extracted facts had
        verifiable citations (the rest were dropped).
      </p>
    </div>
  );
}
