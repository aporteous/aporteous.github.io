// Mirrors ava_core.schemas.entities. Keep in sync (or generate from /openapi.json).

export const FUNNEL_STAGES = ["build", "retrieve", "read", "shortlist", "select", "act"] as const;
export type FunnelStage = (typeof FUNNEL_STAGES)[number];
export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface Brand {
  id: string;
  name: string;
  slug: string;
  primary_domain: string;
  description: string | null;
  market: string | null;
  locale: string;
  aliases: string[];
  created_at: string;
}

export interface Run {
  id: string;
  brand_id: string;
  status: RunStatus;
  stages: FunnelStage[];
  config: Record<string, unknown>;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  total_cost_usd: string;
  created_at: string;
}

export interface Score {
  id: string;
  stage: FunnelStage | null;
  platform_id: string | null;
  competitor_id: string | null;
  dimension: string;
  value: number;
  n: number;
  ci_low: number | null;
  ci_high: number | null;
  details: Record<string, unknown>;
}

export interface Report {
  id: string;
  run_id: string;
  title: string;
  summary: string | null;
  content: {
    highlights?: string[];
    executive_summary?: { top_issues: string[]; recommendations: string[] } | null;
  };
  created_at: string;
}
