"use server";

import { redirect } from "next/navigation";
import { post } from "@/lib/api";
import type { Run } from "@/lib/types";

export async function startRun(brandId: string): Promise<void> {
  const run = await post<Run>(`/v1/brands/${brandId}/runs`, {});
  redirect(`/runs/${run.id}`);
}
