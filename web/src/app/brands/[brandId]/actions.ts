"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { post } from "@/lib/api";
import type { CompetitorStatus, IngestionJob, Run } from "@/lib/types";

export async function startRun(brandId: string): Promise<void> {
  const run = await post<Run>(`/v1/brands/${brandId}/runs`, {});
  redirect(`/runs/${run.id}`);
}

export async function reingest(brandId: string): Promise<void> {
  await post<IngestionJob>(`/v1/brands/${brandId}/ingestions`, {});
  revalidatePath(`/brands/${brandId}`);
}

export async function setCompetitorStatus(
  brandId: string,
  competitorId: string,
  status: CompetitorStatus,
): Promise<void> {
  await post(`/v1/brands/${brandId}/competitors/${competitorId}`, { status }, "PATCH");
  revalidatePath(`/brands/${brandId}`);
}

export async function editCompetitor(brandId: string, competitorId: string, form: FormData): Promise<void> {
  const name = String(form.get("name") ?? "").trim();
  const domain = String(form.get("domain") ?? "").trim();
  await post(
    `/v1/brands/${brandId}/competitors/${competitorId}`,
    { name: name || undefined, domain: domain || null, status: "confirmed" },
    "PATCH",
  );
  revalidatePath(`/brands/${brandId}`);
}

export async function addCompetitor(brandId: string, form: FormData): Promise<void> {
  const name = String(form.get("name") ?? "").trim();
  if (!name) return;
  const domain = String(form.get("domain") ?? "").trim();
  await post(`/v1/brands/${brandId}/competitors`, { name, domain: domain || null });
  revalidatePath(`/brands/${brandId}`);
}
