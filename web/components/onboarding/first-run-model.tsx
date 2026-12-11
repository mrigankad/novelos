"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Search } from "lucide-react";
import { useState } from "react";
import { BrandIcon } from "@/components/brand-icon";
import { AddConnectionSheet } from "@/components/settings/add-connection-sheet";
import { groupProviders } from "@/components/settings/connections-screen";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { settingsApi, settingsKeys, type Connection, type DetectedOffer, type ProviderInfo, type TestResult } from "@/lib/api/settings";

export const MODEL_SETUP_SKIP_KEY = "novelos.firstRun.modelSkipped";
const IMAGE_GROUP = "Image and audio";
const listeners = new Set<() => void>();

export function hasSkippedModelSetup(): boolean {
  try {
    return window.localStorage.getItem(MODEL_SETUP_SKIP_KEY) === "1";
  } catch {
    return false;
  }
}

export function skipModelSetup(): void {
  try {
    window.localStorage.setItem(MODEL_SETUP_SKIP_KEY, "1");
  } catch { /* storage blocked: skip for this page only */ }
  listeners.forEach((l) => l());
}

export function subscribeModelSetup(cb: () => void): () => void {
  listeners.add(cb);
  return () => { listeners.delete(cb); };
}

/** A writing model is any connection whose provider is not image or audio only. */
export function needsModelSetup(connections: Connection[], providers: ProviderInfo[]): boolean {
  const group = new Map(providers.map((p) => [p.id, p.group]));
  return !connections.some((c) => group.get(c.provider) !== IMAGE_GROUP);
}

/** True when the library should show the first-run model step: nothing writes yet. Waits for both lists. */
export function useModelSetupNeeded(): boolean {
  const conns = useQuery({ queryKey: settingsKeys.connections, queryFn: settingsApi.connections });
  const providers = useQuery({ queryKey: settingsKeys.providers, queryFn: settingsApi.providers, staleTime: Infinity });
  if (!conns.data || !providers.data) return false;
  if (conns.data.env_model) return false;
  return needsModelSetup(conns.data.connections, providers.data);
}

/**
 * First run, shown instead of the library until a writing model exists. Pick a sign-in that was
 * found on this machine, or add an API key from the grouped catalogue. The choice is tested with
 * the same Test action as Connections; the writer continues once a test answers, or skips.
 */
export function FirstRunModel({ onContinue, onSkip }: { onContinue: () => void; onSkip: () => void }) {
  const qc = useQueryClient();
  const conns = useQuery({ queryKey: settingsKeys.connections, queryFn: settingsApi.connections });
  const providers = useQuery({ queryKey: settingsKeys.providers, queryFn: settingsApi.providers, staleTime: Infinity });
  const [chosen, setChosen] = useState<Connection | null>(null);
  const [result, setResult] = useState<TestResult | null>(null);
  const [sheet, setSheet] = useState<ProviderInfo | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);

  const refresh = () => qc.invalidateQueries({ queryKey: ["settings"] });
  const test = useMutation({
    mutationFn: (id: string) => settingsApi.test(id),
    onSuccess: (r) => setResult(r),
    onError: (e: Error) => setResult({ ok: false, latency_ms: 0, model: "", error: e.message }),
  });
  const useOffer = useMutation({
    mutationFn: (offer: DetectedOffer) => settingsApi.create({ provider: offer.provider, base_url: offer.base_url }),
    onSuccess: (c) => {
      setError(null);
      setChosen(c);
      setResult(null);
      void refresh();
      test.mutate(c.id);
    },
    onError: (e: Error) => setError(e.message),
  });

  const label = (c: Connection) => providers.data?.find((p) => p.id === c.provider)?.label ?? c.label;
  const ok = result?.ok === true;
  const catalogue = (providers.data ?? []).filter((p) => p.needs_key && p.group !== IMAGE_GROUP);
  const groups = groupProviders(catalogue, query);
  const offers = conns.data?.detected ?? [];

  return (
    <section aria-label="Choose a model" className="mx-auto max-w-3xl px-4 py-10 sm:px-8 sm:py-16">
      <p className="eyebrow mb-3">First run</p>
      <h1 className="font-display text-[40px] font-bold leading-[1.05] tracking-[-0.03em] text-ink">
        Choose the model that writes with you
      </h1>
      <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-body">
        Novel OS runs its agents on a model you already have, or one you add with a key. Nothing is sent
        anywhere until you write or ask an agent for help. You can change this later in Connections.
      </p>

      <div className="mt-10">
        <h2 className="label mb-3">Found on this machine</h2>
        {offers.length === 0 ? (
          <p className="text-[14px] text-body">Nothing was found here. Add an API key below, or install a sign-in tool and come back.</p>
        ) : (
          <ul className="divide-y divide-rule border-y border-rule">
            {offers.map((o) => (
              <li key={o.provider} className="flex min-h-10 items-center gap-3 py-2">
                <BrandIcon id={o.provider} size="sm" tile />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14px] font-semibold text-ink">{o.label}</p>
                  <p className="truncate text-[12px] text-body">{o.reason}</p>
                </div>
                <Button size="sm" variant="secondary" disabled={useOffer.isPending} onClick={() => useOffer.mutate(o)}>
                  Use this
                </Button>
              </li>
            ))}
          </ul>
        )}
        {error && <p role="alert" className="mt-3 text-[13px] text-fail">{error}</p>}
      </div>

      {chosen && (
        <div className="mt-8 flex flex-wrap items-center gap-3 border border-rule px-4 py-3" aria-live="polite">
          <span className="min-w-0 flex-1 text-[14px] text-ink">
            <span className="font-semibold">{label(chosen)}</span>
            {" · "}
            {test.isPending && "Testing the connection…"}
            {!test.isPending && result?.ok && (
              <span className="inline-flex items-center gap-1.5 text-pass">
                <Check className="h-3.5 w-3.5" strokeWidth={2} aria-hidden /> Answered in {result.latency_ms} ms{result.model ? ` as ${result.model}` : ""}
              </span>
            )}
            {!test.isPending && result && !result.ok && <span className="text-fail">{result.error ?? "The test failed."}</span>}
          </span>
          <Button size="sm" variant="ghost" disabled={test.isPending} onClick={() => test.mutate(chosen.id)}>Test again</Button>
        </div>
      )}

      <div className="mt-10">
        <h2 className="label mb-3">Add an API key</h2>
        <label className="sr-only" htmlFor="first-run-provider-search">Search providers</label>
        <div className="relative mb-4">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" strokeWidth={1.75} aria-hidden />
          <Input id="first-run-provider-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder={`Search ${catalogue.length} providers`} className="pl-9" />
        </div>
        {groups.length === 0 && <p className="text-[14px] text-body">No provider matches “{query}”.</p>}
        {groups.map(([group, items]) => (
          <div key={group} className="mb-6" aria-label={group}>
            <h3 className="mb-2 text-[12px] font-semibold text-body">{group}</h3>
            <ul className="divide-y divide-rule border-y border-rule">
              {items.map((p) => (
                <li key={p.id}>
                  <button type="button" onClick={() => setSheet(p)}
                    className="flex min-h-10 w-full items-center gap-3 py-2 text-left transition-colors hover:bg-sheet">
                    <BrandIcon id={p.id} size="sm" tile />
                    <span className="min-w-0 flex-1 truncate text-[14px] text-ink">{p.label}</span>
                    <span className="hidden truncate text-[12px] text-body sm:block sm:max-w-[45%]">{p.description}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      <AddConnectionSheet provider={sheet} onClose={() => setSheet(null)}
        onSaved={(c) => { setChosen(c); setResult(null); void refresh(); test.mutate(c.id); }} />

      <div className="mt-10 flex flex-wrap items-center justify-end gap-2 border-t border-rule pt-6">
        <Button variant="ghost" onClick={() => { skipModelSetup(); onSkip(); }}>Skip for now</Button>
        <Button disabled={!ok} onClick={onContinue}>Continue to the library</Button>
      </div>
    </section>
  );
}
