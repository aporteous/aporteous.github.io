"use client";

import { useActionState } from "react";
import { createBrand, type CreateBrandState } from "@/app/actions";

const input =
  "w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";

export function NewBrandForm() {
  const [state, action, pending] = useActionState<CreateBrandState, FormData>(createBrand, { error: null });
  return (
    <form action={action} className="grid gap-3 rounded-lg border border-slate-200 bg-white p-4 sm:grid-cols-[2fr_1fr_1fr_1fr_auto] sm:items-end dark:border-slate-800 dark:bg-slate-900">
      <label className="text-xs text-slate-500">
        Root URL
        <input name="root_url" required placeholder="https://www.example.com" className={input} />
      </label>
      <label className="text-xs text-slate-500">
        Name (optional)
        <input name="name" placeholder="From the site" className={input} />
      </label>
      <label className="text-xs text-slate-500">
        Country
        <input name="country" placeholder="GB" maxLength={2} className={input} />
      </label>
      <label className="text-xs text-slate-500">
        Language
        <input name="language" placeholder="en-GB" className={input} />
      </label>
      <button
        disabled={pending}
        className="rounded bg-brand px-4 py-2 text-sm font-medium text-white hover:opacity-90 disabled:opacity-50"
      >
        {pending ? "Adding…" : "Add & analyse"}
      </button>
      {state.error && <p className="text-sm text-rose-600 sm:col-span-5">{state.error}</p>}
    </form>
  );
}
