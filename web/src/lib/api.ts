import type { Brand, Competitor, IngestionJob, Profile, Report, Run, Score } from "./types";

// Server components call the API directly (inside docker: http://api:8000).
const API_URL = process.env.API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { cache: "no-store" });
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${path}`);
  return (await res.json()) as T;
}

async function orNull<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p;
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

export async function post<T>(path: string, body: unknown, method: "POST" | "PATCH" = "POST"): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${path}: ${await res.text()}`);
  return (await res.json()) as T;
}

export const api = {
  brands: () => get<Brand[]>("/v1/brands"),
  brand: (id: string) => get<Brand>(`/v1/brands/${id}`),
  runs: (brandId: string) => get<Run[]>(`/v1/brands/${brandId}/runs`),
  run: (id: string) => get<Run>(`/v1/runs/${id}`),
  scores: (runId: string) => get<Score[]>(`/v1/runs/${runId}/scores`),
  report: (runId: string) => get<Report>(`/v1/runs/${runId}/report`),
  profile: (brandId: string) => orNull(get<Profile>(`/v1/brands/${brandId}/profile`)),
  ingestions: (brandId: string) => get<IngestionJob[]>(`/v1/brands/${brandId}/ingestions`),
  competitors: (brandId: string) => get<Competitor[]>(`/v1/brands/${brandId}/competitors`),
};
