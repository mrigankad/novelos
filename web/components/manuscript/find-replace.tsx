"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input } from "@/components/ui/field";
import { EmptyState, Page, PageHeader, Skeleton } from "@/components/ui/page";
import { QueryError } from "@/components/ui/query-state";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";
import {
  type Change, type ChapterMatches, findKey, type FindOptions, findReplaceApi, type FoundMatch, matchKey, picksOf,
} from "@/lib/api/find-replace";
import { friendlyError } from "@/lib/errors";

const TYPING_PAUSE_MS = 250;
/** Rows shown per chapter before "Show all". */
const ROWS = 50;
const NONE: ReadonlySet<string> = new Set();

const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const matches = (n: number) => count(n, "match", "matches");

export function FindReplace({ id, query = "", replacement = "" }: { id: string; query?: string; replacement?: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [form, setForm] = useState<FindOptions>({
    query, replacement, match_case: false, whole_word: true, keep_capitals: true,
  });
  const [search, setSearch] = useState(form);
  const [skipped, setSkipped] = useState(NONE);
  const [done, setDone] = useState<{ replaced: number; changes: Change[] } | null>(null);
  const [conflict, setConflict] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setSearch(form), TYPING_PAUSE_MS);
    return () => clearTimeout(t);
  }, [form]);

  const active = search.query.trim() !== "";
  const result = useQuery({
    queryKey: findKey(id, search), queryFn: () => findReplaceApi.find(id, search),
    enabled: active, placeholderData: keepPreviousData, staleTime: 0,
  });
  const found = active ? result.data : undefined;
  const settled = search === form && !result.isFetching;

  const edit = (patch: Partial<FindOptions>) => {
    setForm((f) => ({ ...f, ...patch }));
    setDone(null);
    setConflict("");
    // Another replacement keeps the ticks; another search starts over.
    if (Object.keys(patch).some((k) => k !== "replacement" && k !== "keep_capitals")) setSkipped(NONE);
  };
  const tick = (keys: string[], on: boolean) => setSkipped((prev) => {
    const next = new Set(prev);
    for (const k of keys) { if (on) next.delete(k); else next.add(k); }
    return next;
  });

  const refresh = () => qc.invalidateQueries({ queryKey: ["p", id, "chapter"] });
  const picks = found ? picksOf(found, skipped) : [];
  const picked = picks.reduce((n, p) => n + p.starts.length, 0);
  const deleting = form.replacement === "";

  const replace = useMutation({
    mutationFn: () => findReplaceApi.replace(id, search, picks),
    onMutate: () => { setDone(null); setConflict(""); },
    onSuccess: (r) => { setDone(r); setSkipped(NONE); void refresh(); void qc.invalidateQueries({ queryKey: ["p", id, "codex", "continuity"] }); },
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409) { setConflict(e.message); void refresh(); } else toast(friendlyError(e), "error");
    },
  });
  const undo = useMutation({
    mutationFn: (changes: Change[]) => findReplaceApi.undo(id, changes),
    onSuccess: (r) => { setDone(null); void refresh(); toast(`Undone in ${count(r.chapters.length, "chapter")}`, "success"); },
    onError: (e) => toast(
      e instanceof ApiError && e.status === 409 ? `${e.message} Restore it from Drafts and versions instead.` : friendlyError(e), "error"),
  });

  return (
    <Page wide>
      <PageHeader title="Find and replace"
        description="Search every chapter, see each change in its sentence, and replace only the ones you keep ticked." />

      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        <Field label="Find">
          <Input autoFocus value={form.query} maxLength={500} onChange={(e) => edit({ query: e.target.value })} />
        </Field>
        <Field label="Replace with">
          <Input value={form.replacement} maxLength={500} onChange={(e) => edit({ replacement: e.target.value })} />
        </Field>
      </div>
      <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2">
        <Option label="Match case" checked={form.match_case} onChange={(v) => edit({ match_case: v })} />
        <Option label="Whole words" checked={form.whole_word} onChange={(v) => edit({ whole_word: v })} />
        <Option label="Keep capitals" checked={form.keep_capitals} onChange={(v) => edit({ keep_capitals: v })} />
      </div>

      {done && (
        <Notice title={`Replaced ${matches(done.replaced)} in ${count(done.changes.length, "chapter")}`}
          body={<>The earlier text of each chapter is kept in <Link href={`/p/${id}/versions`} className="font-semibold text-gall hover:underline">Drafts and versions</Link>.</>}
          action={<Button variant="secondary" size="sm" disabled={undo.isPending} onClick={() => undo.mutate(done.changes)}>Undo all</Button>} />
      )}
      {conflict && (
        <Notice warn title="Nothing was replaced" body={`${conflict} The matches below are up to date; check them and replace again.`} />
      )}

      {active && result.isError && <div className="mt-6"><QueryError title="Couldn't search the manuscript" error={result.error} onRetry={() => void result.refetch()} /></div>}
      {active && result.isLoading && <Skeleton className="mt-6 h-60" />}
      {found && found.total === 0 && !result.isPlaceholderData && !done && (
        <div className="mt-6"><EmptyState title={`No matches for "${search.query}"`} body="Check the spelling, or turn off Whole words or Match case." /></div>
      )}

      {found && found.total > 0 && (
        <>
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-y border-rule py-3">
            <p className="text-[14px] text-body" aria-live="polite">
              {found.truncated ? <>More than {matches(found.total)}. Make the search more specific to replace.</> : (
                <><span className="font-semibold text-ink">{picked.toLocaleString()} of {matches(found.total)}</span> selected in {count(picks.length, "chapter")}</>
              )}
            </p>
            <Button variant={deleting ? "danger" : "primary"} onClick={() => replace.mutate()}
              disabled={!settled || result.isError || found.truncated || picked === 0 || replace.isPending}>
              {deleting ? "Delete" : "Replace"} {matches(picked)}
            </Button>
          </div>
          <div className="mt-6 space-y-5">
            {found.chapters.map((c) => (
              <ChapterGroup key={c.id} projectId={id} chapter={c} skipped={skipped} onTick={tick} preview={!deleting} />
            ))}
          </div>
        </>
      )}
    </Page>
  );
}

function ChapterGroup({ projectId, chapter, skipped, onTick, preview }: {
  projectId: string; chapter: ChapterMatches; skipped: ReadonlySet<string>; onTick: (keys: string[], on: boolean) => void; preview: boolean;
}) {
  const [all, setAll] = useState(false);
  const keys = chapter.matches.map((m) => matchKey(chapter, m));
  const on = keys.filter((k) => !skipped.has(k)).length;
  const title = `${chapter.number}. ${chapter.title || "Untitled"}`;
  const rows = all ? chapter.matches : chapter.matches.slice(0, ROWS);
  return (
    <section aria-label={title}>
      <div className="flex h-10 items-center gap-3">
        <Checkbox label={`All matches in ${title}`} checked={on === keys.length ? true : on === 0 ? false : "mixed"} onChange={(v) => onTick(keys, v)} />
        <h2 className="min-w-0 flex-1 truncate text-[14px] font-semibold text-ink">{title}</h2>
        <span className="text-[13px] text-body">{on} of {keys.length}</span>
        <Link href={`/p/${projectId}/write/${chapter.number}`} className="text-[13px] font-semibold text-gall hover:underline">Open chapter</Link>
      </div>
      <ul>
        {rows.map((m, i) => (
          <MatchRow key={m.start} match={m} checked={!skipped.has(keys[i])} preview={preview} onChange={(v) => onTick([keys[i]], v)} />
        ))}
      </ul>
      {!all && chapter.matches.length > ROWS && (
        <Button variant="ghost" size="sm" onClick={() => setAll(true)}>Show all {matches(chapter.matches.length)}</Button>
      )}
    </section>
  );
}

function MatchRow({ match: m, checked, preview, onChange }: { match: FoundMatch; checked: boolean; preview: boolean; onChange: (v: boolean) => void }) {
  return (
    <li className="flex items-start gap-3 border-t border-rule py-1.5">
      <span className="flex h-6 items-center"><Checkbox label={`${m.before}${m.found}${m.after}`.trim()} checked={checked} onChange={onChange} /></span>
      <p className={clsx("min-w-0 break-words font-prose text-[16px] leading-6", checked ? "text-prose" : "text-body")}>
        {m.before}
        {checked && preview
          ? <><del className="text-fail">{m.found}</del> <ins className="font-semibold text-pass no-underline">{m.replacement}</ins></>
          : <span className="font-semibold text-ink">{m.found}</span>}
        {m.after}
      </p>
    </li>
  );
}

function Option({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex items-center gap-2">
      <Switch label={label} checked={checked} onChange={onChange} />
      <span className="text-[13px] text-ink">{label}</span>
    </div>
  );
}

function Notice({ title, body, action, warn }: { title: string; body: ReactNode; action?: ReactNode; warn?: boolean }) {
  return (
    <div role="status" className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-[10px] bg-sheet px-4 py-3">
      <div className="min-w-0">
        <p className={clsx("text-[14px] font-semibold", warn ? "text-warn" : "text-ink")}>{title}</p>
        <p className="text-[13px] text-body">{body}</p>
      </div>
      {action}
    </div>
  );
}
