// Mirrors ava_core.schemas.entities. Keep in sync (or generate from /openapi.json).

export const FUNNEL_STAGES = ["build", "retrieve", "read", "shortlist", "select", "act"] as const;
export type FunnelStage = (typeof FUNNEL_STAGES)[number];
export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface Market {
  country: string | null;
  language: string | null;
}

export interface Brand {
  id: string;
  name: string;
  slug: string;
  primary_domain: string;
  root_url: string | null;
  country: string | null;
  language: string | null;
  description: string | null;
  market_description: string | null;
  aliases: string[];
  created_at: string;
}

export interface IngestionJob {
  id: string;
  brand_id: string;
  status: RunStatus;
  root_url: string;
  max_pages: number;
  stats: {
    pages_ok?: number;
    pages_by_type?: Record<string, number>;
    js_dependent_pages?: number;
    chunks?: number;
    competitors_suggested?: number;
    citations?: { facts_total: number; facts_kept: number; issues: number };
    warnings?: string[];
  };
  site: { ai_agents_allowed?: Record<string, boolean>; llms_txt_found?: boolean };
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  created_at: string;
}

export interface CitedFact {
  value: string;
  source_urls: string[];
  quote: string | null;
}

export const FACT_LISTS = [
  "value_propositions",
  "target_segments",
  "differentiators",
  "products_and_services",
  "pricing",
  "delivery",
  "returns",
  "loyalty",
  "locations",
  "proof_points",
  "primary_actions",
] as const;
export type FactList = (typeof FACT_LISTS)[number];

export type ProfileData = {
  brand_name: CitedFact | null;
  summary: CitedFact | null;
  category: CitedFact | null;
  gaps: string[];
} & Record<FactList, CitedFact[]>;

export interface Profile {
  id: string;
  version: number;
  source: string;
  data: ProfileData;
  citation_report: { facts_total?: number; facts_kept?: number; issues?: unknown[] };
  created_at: string;
}

export type CompetitorStatus = "suggested" | "confirmed" | "rejected";

export interface Competitor {
  id: string;
  name: string;
  domain: string | null;
  status: CompetitorStatus;
  source: string;
  rationale: string | null;
  confidence: number | null;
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
