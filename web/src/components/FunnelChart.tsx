import { FUNNEL_STAGES, type FunnelStage, type Score } from "@/lib/types";

const LABELS: Record<FunnelStage, string> = {
  build: "Build",
  retrieve: "Retrieve",
  read: "Read",
  shortlist: "Shortlist",
  select: "Select",
  act: "Act",
};

const HINTS: Record<FunnelStage, string> = {
  build: "Is the proposition machine-legible at source?",
  retrieve: "Do agents find and cite you?",
  read: "Do agents understand you correctly?",
  shortlist: "Do you make the consideration set?",
  select: "Do agents pick you?",
  act: "Can agents complete the action?",
};

/** Horizontal bar per funnel stage (overall, all platforms). */
export function FunnelChart({ scores }: { scores: Score[] }) {
  const byStage = new Map(
    scores
      .filter((s) => s.dimension === "stage_score" && s.platform_id === null && s.stage)
      .map((s) => [s.stage as FunnelStage, s]),
  );
  return (
    <ol className="space-y-3">
      {FUNNEL_STAGES.map((stage, i) => {
        const s = byStage.get(stage);
        return (
          <li key={stage} className="grid grid-cols-[8rem_1fr_4rem] items-center gap-3">
            <div>
              <div className="text-sm font-medium">
                {i + 1}. {LABELS[stage]}
              </div>
              <div className="text-xs text-slate-500">{HINTS[stage]}</div>
            </div>
            <div className="h-3 overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
              {s && (
                <div
                  className="h-full rounded bg-brand"
                  style={{ width: `${Math.max(0, Math.min(100, s.value))}%` }}
                  title={s.ci_low !== null ? `95% CI ${s.ci_low}–${s.ci_high} (n=${s.n})` : `n=${s.n}`}
                />
              )}
            </div>
            <div className="text-right font-mono text-sm tabular-nums">
              {s ? s.value.toFixed(0) : "—"}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
