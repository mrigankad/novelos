"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { Camera, ChevronDown, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { fmt } from "@/components/manuscript/bits";
import { alternatesLabel, groupVersions, versionLabel } from "@/components/manuscript/version-groups";
import { diffStats, wordDiff } from "@/components/manuscript/word-diff";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { EmptyState, Page, PageHeader, Skeleton } from "@/components/ui/page";
import { useToast } from "@/components/ui/toast";
import { bk, bookApi, type Version } from "@/lib/api/book";
import { useRouteParams } from "@/lib/route-params";

const when = (iso: string) => new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
  .toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

export default function VersionsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  const qc = useQueryClient();
  const toast = useToast();
  const chapters = useQuery({ queryKey: bk.chapters(id), queryFn: () => bookApi.chapters(id) });
  const [picked, setPicked] = useState<number | null>(null);
  const n = picked ?? chapters.data?.find((c) => c.word_count > 0)?.number ?? chapters.data?.[0]?.number ?? null;
  const chapter = useQuery({ queryKey: bk.chapter(id, n ?? 0), queryFn: () => bookApi.chapter(id, n!), enabled: n !== null });
  const versions = useQuery({ queryKey: bk.versions(id, n ?? 0), queryFn: () => bookApi.versions(id, n!), enabled: n !== null });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected: Version | undefined = versions.data?.find((v) => v.id === selectedId) ?? versions.data?.[0];
  const groups = useMemo(() => groupVersions(versions.data ?? []), [versions.data]);
  // Alternates stay collapsed under their draft until opened, or until one of them is selected.
  const [openGroups, setOpenGroups] = useState<Set<string>>(() => new Set());

  const parts = useMemo(() => (selected && chapter.data ? wordDiff(selected.text, chapter.data.text) : []), [selected, chapter.data]);
  const stats = diffStats(parts);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["p", id, "chapter"] });
  };
  const restore = useMutation({
    mutationFn: (v: Version) => bookApi.restore(id, v.id),
    onSuccess: () => { refresh(); toast("Restored. The previous text was kept as a version.", "success"); },
    onError: (e) => toast(String(e), "error"),
  });
  const choose = useMutation({
    mutationFn: (v: Version) => bookApi.useAlternate(id, v.id),
    onSuccess: () => { refresh(); setSelectedId(null); toast("Alternate is now the current text. The text it replaced was kept as a version.", "success"); },
    onError: (e) => toast(String(e), "error"),
  });
  const snap = useMutation({
    mutationFn: () => bookApi.snapshot(id, n!, "Manual snapshot"),
    onSuccess: () => { refresh(); toast("Snapshot saved", "success"); },
  });

  return (
    <Page wide>
      <PageHeader eyebrow="History" title="Drafts and versions" description="Every snapshot and agent pass, per chapter. Compare any version with the current text and restore it."
        actions={n !== null && <Button variant="secondary" onClick={() => snap.mutate()} disabled={snap.isPending}><Camera className="h-4 w-4" strokeWidth={1.75} /> Snapshot now</Button>} />

      <div className="mt-8 flex items-center gap-3">
        <label htmlFor="chapter" className="text-[13px] font-semibold">Chapter</label>
        <Select<number> id="chapter" aria-label="Chapter" value={n} onChange={(v) => { setPicked(v); setSelectedId(null); }} className="min-w-[14rem]"
          options={(chapters.data ?? []).map((c) => ({ value: c.number, label: `${c.number}. ${c.title || "Untitled"}` }))} />
      </div>

      {chapters.data?.length === 0 && <div className="mt-8"><EmptyState title="No chapters yet" /></div>}
      {versions.isLoading && <Skeleton className="mt-8 h-60" />}
      {versions.data && versions.data.length === 0 && (
        <div className="mt-8"><EmptyState title="No versions yet" body="Press Ctrl+S while writing to take a snapshot. Large edits are snapshotted automatically." /></div>
      )}

      {versions.data && versions.data.length > 0 && (
        <div className="mt-8 grid gap-10 lg:grid-cols-[300px_1fr]">
          <ol className="relative border-l border-rule pl-5">
            {groups.map((g) => {
              const isOpen = openGroups.has(g.version.id) || g.alternates.some((a) => a.id === selected?.id);
              const toggle = () => setOpenGroups((prev) => {
                const next = new Set(prev);
                if (next.has(g.version.id)) next.delete(g.version.id); else next.add(g.version.id);
                return next;
              });
              return (
                <li key={g.version.id} className="relative mb-1">
                  <VersionDot produced={g.version.produced_by} current={g.version.id === selected?.id} />
                  <VersionButton v={g.version} selected={g.version.id === selected?.id} onPick={() => setSelectedId(g.version.id)} />
                  {g.alternates.length > 0 && (
                    <div className="ml-3 mt-0.5">
                      <button type="button" aria-expanded={isOpen} onClick={toggle}
                        className="flex h-8 items-center gap-1.5 rounded-[8px] px-3 text-[12px] font-semibold text-gall hover:bg-sheet">
                        <ChevronDown className={clsx("h-3.5 w-3.5 transition-transform", isOpen && "rotate-180")} strokeWidth={1.75} aria-hidden />
                        {alternatesLabel(g.alternates.length)}
                      </button>
                      {isOpen && (
                        <ol className="ml-2 border-l border-rule pl-4">
                          {g.alternates.map((a) => (
                            <li key={a.id} className="relative mb-1">
                              <VersionDot produced={a.produced_by} current={a.id === selected?.id} small />
                              <VersionButton v={a} selected={a.id === selected?.id} onPick={() => setSelectedId(a.id)} />
                            </li>
                          ))}
                        </ol>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ol>

          {selected && (
            <div className="min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-4">
                <p className="text-[13px] text-body">
                  This version compared with the current text:{" "}
                  <span className="font-semibold text-pass">+{stats.added}</span>{" "}
                  <span className="font-semibold text-fail">−{stats.removed}</span> words
                </p>
                <div className="flex flex-wrap gap-2">
                  {selected.kind === "candidate" && (
                    <Button size="sm" onClick={() => choose.mutate(selected)} disabled={choose.isPending}>Use this one</Button>
                  )}
                  <Button variant="secondary" size="sm" onClick={() => restore.mutate(selected)} disabled={restore.isPending || (stats.added === 0 && stats.removed === 0)}>
                    <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} /> Restore this version
                  </Button>
                </div>
              </div>
              <div className="prose-book mt-6 max-w-[680px] whitespace-pre-wrap">
                {parts.length === 0 && <p className="text-muted">Empty.</p>}
                {parts.map((p, i) => p.type === "same" ? <span key={i}>{p.text}</span>
                  : p.type === "add"
                    ? <ins key={i} title="In the current text" className="bg-[color-mix(in_srgb,var(--color-pass)_14%,transparent)] no-underline">{p.text}</ins>
                    : <del key={i} title="Only in this version" className="bg-[color-mix(in_srgb,var(--color-fail)_12%,transparent)] text-fail">{p.text}</del>)}
              </div>
            </div>
          )}
        </div>
      )}
    </Page>
  );
}

function VersionDot({ produced, current, small }: { produced: string; current: boolean; small?: boolean }) {
  return (
    <span aria-hidden className={clsx("absolute top-4 rounded-full border-[1.5px]",
      small ? "-left-[calc(1rem+1px)] h-2 w-2" : "-left-[25px] h-2.5 w-2.5",
      produced.startsWith("agent") ? "border-gall bg-gall" : "border-ink bg-paper", current && "bg-ink")} />
  );
}

function VersionButton({ v, selected, onPick }: { v: Version; selected: boolean; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick}
      className={clsx("w-full rounded-[10px] px-3 py-2.5 text-left", selected ? "bg-sheet" : "hover:bg-sheet")}>
      <span className="block text-[14px] font-semibold text-ink">{versionLabel(v)}</span>
      <span className="block text-[12px] text-body">{when(v.created_at)} · {fmt(v.word_count)} words · {v.produced_by}</span>
    </button>
  );
}
