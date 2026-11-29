"use server";

import { redirect } from "next/navigation";
import { post } from "@/lib/api";
import type { Brand, IngestionJob } from "@/lib/types";

export interface CreateBrandState {
  error: string | null;
}

export async function createBrand(_prev: CreateBrandState, form: FormData): Promise<CreateBrandState> {
  const str = (k: string) => {
    const v = form.get(k);
    return typeof v === "string" && v.trim() ? v.trim() : null;
  };
  const rootUrl = str("root_url");
  if (!rootUrl) return { error: "Enter the site's root URL." };
  const country = str("country");
  const language = str("language");
  let brandId: string;
  try {
    const created = await post<{ brand: Brand; ingestion: IngestionJob | null }>("/v1/brands", {
      root_url: rootUrl.includes("://") ? rootUrl : `https://${rootUrl}`,
      name: str("name"),
      market: country || language ? { country, language } : null,
    });
    brandId = created.brand.id;
  } catch (e) {
    return { error: e instanceof Error ? e.message : String(e) };
  }
  redirect(`/brands/${brandId}`);
}
