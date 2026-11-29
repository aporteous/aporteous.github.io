import Link from "next/link";
import { NewBrandForm } from "@/components/NewBrandForm";
import { api } from "@/lib/api";
import type { Brand } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function Home() {
  let brands: Brand[] = [];
  let error: string | null = null;
  try {
    brands = await api.brands();
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  return (
    <section>
      <h1 className="mb-6 text-2xl font-semibold">Brands</h1>
      <div className="mb-8">
        <NewBrandForm />
      </div>
      {error && (
        <p className="rounded border border-rose-300 bg-rose-50 p-3 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-200">
          Could not reach the API ({error}). Is <code>make dev</code> running?
        </p>
      )}
      {!error && brands.length === 0 && (
        <p className="text-slate-500">
          No brands yet. Add one above with its website and target market.
        </p>
      )}
      <ul className="grid gap-3 sm:grid-cols-2">
        {brands.map((b) => (
          <li key={b.id}>
            <Link
              href={`/brands/${b.id}`}
              className="block rounded-lg border border-slate-200 bg-white p-4 hover:border-brand dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="font-medium">{b.name}</div>
              <div className="text-sm text-slate-500">{b.primary_domain}</div>
              {(b.country || b.language) && (
                <div className="mt-1 text-xs text-slate-400">{[b.country, b.language].filter(Boolean).join(" · ")}</div>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
