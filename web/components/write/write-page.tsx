"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { JSONContent } from "@tiptap/react";
import { clsx } from "clsx";
import { Bot, Check, ListTree, Loader2, Plus, Sparkles, X } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Chevron } from "@/components/ui/arrows";
import ChapterAgentPanel from "@/components/agents/chapter-panel";
import { fmt, StatusDot } from "@/components/manuscript/bits";
import { Binder } from "@/components/manuscript/binder";
import { FindingRow } from "@/components/manuscript/findings";
import { SuggestionsPanel, useSuggestions } from "@/components/manuscript/suggestions";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/field";
import { Drawer } from "@/components/ui/drawer";
import { Select } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { QueryError } from "@/components/ui/query-state";
import { Skeleton } from "@/components/ui/page";
import { tabPanelProps, Tabs, type TabItem } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { ApiError, projectsApi, qk, sendKeepalive, type Project } from "@/lib/api";
import { friendlyError } from "@/lib/errors";
import { useRouteParams } from "@/lib/route-params";
import { agentsApi, type Run } from "@/lib/api/agents";
import { actLabel, type Beat, beatText, beatWords, type BeatReport, bk, bookApi, type Chapter, type ChapterPatch } from "@/lib/api/book";

const ProseEditor = dynamic(() => import("@/components/manuscript/editor"), {
  ssr: false,
  loading: () => <div className="space-y-3"><Skeleton className="h-5" /><Skeleton className="h-5" /><Skeleton className="h-5 w-2/3" /></div>,
});

type Mode = "plan" | "write" | "revise";
const MODES: TabItem<Mode>[] = [
  { id: "plan", label: "plan" },
  { id: "write", label: "write" },
  { id: "revise", label: "revise" },
];
type SaveState = "idle" | "pending" | "saving" | "saved" | "error";

const MAX_RETRIES = 6;
const countWords =(t: string) => (t.match(/[\p{L}\p{N}_][\p{L}\p{N}_'’-]*/gu) ?? []).length;
const isTyping = (el: EventTarget | null) =>
  el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));

export default function WritePage({ params }: { params: Promise<{ id: string; n: string }> }) {
  const { id, n } = useRouteParams("/p/[id]/write/[n]", params);
  return <Suspense><WriteScreen key={n} id={id} n={Number(n)} /></Suspense>;
}

function WriteScreen({ id, n }: { id: string; n: number }) {
  const router = useRouter();
  const search = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [mode, setMode] = useState<Mode>(() => (["plan", "write", "revise"].includes(search.get("mode") ?? "") ? search.get("mode") as Mode : "write"));
  const [binderOpen, setBinderOpen] = useState(true);
  // Below the inline breakpoints, binder / suggestions / agents open as drawers.
  const [sheet, setSheet] = useState<"binder" | "suggestions" | "agents" | null>(null);
  const chapters = useQuery({ queryKey: bk.chapters(id), queryFn: () => bookApi.chapters(id) });
  const chapter = useQuery({ queryKey: bk.chapter(id, n), queryFn: () => bookApi.chapter(id, n) });
  const project = useQuery({ queryKey: qk.project(id), queryFn: () => projectsApi.get(id) });
  const quiet = project.data?.quiet_mode ?? true;
  const quietMode = useMutation({
    mutationFn: (on: boolean) => projectsApi.update(id, { quiet_mode: on }),
    onMutate: async (on) => {
      const prev = qc.getQueryData<Project>(qk.project(id));
      if (prev) qc.setQueryData<Project>(qk.project(id), { ...prev, quiet_mode: on });
      return { prev };
    },
    onSuccess: (p) => qc.setQueryData(qk.project(id), p),
    onError: (e, _on, ctx) => {
      if (ctx?.prev) qc.setQueryData(qk.project(id), ctx.prev);
      toast(`Couldn't change quiet mode: ${friendlyError(e)}`, "error");
    },
  });

  // ---- saving (debounced 800ms) ------------------------------------------------
  const pending = useRef<ChapterPatch>({});
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [save, setSave] = useState<SaveState>("idle");
  const [liveWords, setLiveWords] = useState<number | null>(null);

  // Failed saves retry with backoff (1s, 2s, 4s ... capped at 30s) and stay pending
  // until one lands. `failures` counts the current streak; the toast fires once per streak.
  const failures = useRef(0);
  const flushRef = useRef<() => Promise<void>>(async () => {});
  const flush = useCallback(async () => {
    if (timer.current) { clearTimeout(timer.current); timer.current = null; }
    const body = pending.current;
    if (!Object.keys(body).length) return;
    pending.current = {};
    setSave("saving");
    try {
      const saved = await bookApi.updateChapter(id, n, body);
      failures.current = 0;
      qc.setQueryData(bk.chapter(id, n), saved);
      void qc.invalidateQueries({ queryKey: bk.chapters(id) });
      void qc.invalidateQueries({ queryKey: ["p", id, "codex", "continuity"] });
      setSave(Object.keys(pending.current).length ? "pending" : "saved");
    } catch (e) {
      pending.current = { ...body, ...pending.current };
      failures.current += 1;
      setSave("error");
      if (failures.current === 1) toast(`Couldn't save: ${friendlyError(e)}. Retrying.`, "error");
      if (failures.current <= MAX_RETRIES) {
        const delay = Math.min(30_000, 1000 * 2 ** (failures.current - 1));
        timer.current = setTimeout(() => void flushRef.current(), delay);
      } else {
        toast("Still couldn't save this chapter. Keep this tab open and check your connection.", "error");
      }
    }
  }, [id, n, qc, toast]);
  useEffect(() => { flushRef.current = flush; }, [flush]);

  const queue = useCallback((patch: ChapterPatch) => {
    pending.current = { ...pending.current, ...patch };
    setSave("pending");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void flush(), 800);
  }, [flush]);

  // Unload path: send whatever is pending with keepalive so it outlives the page.
  const flushOnUnload = useCallback(() => {
    if (timer.current) { clearTimeout(timer.current); timer.current = null; }
    const body = pending.current;
    if (!Object.keys(body).length) return;
    pending.current = {};
    sendKeepalive("PATCH", `/projects/${id}/chapters/${n}`, body);
  }, [id, n]);

  useEffect(() => {
    const onVisibility = () => { if (document.visibilityState === "hidden") void flush(); };
    window.addEventListener("pagehide", flushOnUnload);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("pagehide", flushOnUnload);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [flush, flushOnUnload]);

  // Save whatever is left when leaving the chapter.
  useEffect(() => () => { void flush(); }, [flush]);

  // Each edit restarts the Editor's idle timer (quiet mode: 8 s after the last keystroke).
  const [typedAt, setTypedAt] = useState(0);
  const [suggestTick, setSuggestTick] = useState(0);

  const onEditorChange = useCallback((doc: JSONContent, text: string) => {
    setLiveWords(countWords(text));
    setTypedAt(Date.now());
    queue({ doc: doc as Record<string, unknown>, text });
  }, [queue]);

  // ---- keyboard: Ctrl+S snapshot, [ and ] for prev/next -------------------------
  const rows = chapters.data ?? [];
  const idx = rows.findIndex((c) => c.number === n);
  const prev = idx > 0 ? rows[idx - 1] : null;
  const next = idx >= 0 && idx < rows.length - 1 ? rows[idx + 1] : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void (async () => {
          await flush();
          try {
            await bookApi.snapshot(id, n, "Manual snapshot");
            void qc.invalidateQueries({ queryKey: bk.versions(id, n) });
            toast("Snapshot saved", "success");
          } catch (err) { toast(String(err), "error"); }
        })();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "e") {
        e.preventDefault();
        setMode("revise");
        setSuggestTick((t) => t + 1); // ask the Editor now (Ctrl+Shift+E)
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e.target)) return;
      if (e.key === "[" && prev) router.push(`/p/${id}/write/${prev.number}`);
      if (e.key === "]" && next) router.push(`/p/${id}/write/${next.number}`);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [flush, id, n, prev, next, qc, router, toast]);

  // ---- Editor suggestions (Revise mode) -----------------------------------------
  const suggestions = useSuggestions(id, n);
  const [activeSugg, setActiveSugg] = useState<string | null>(null);
  const [editorRev, setEditorRev] = useState(0);
  const openSugg = useMemo(() => (mode === "revise" ? suggestions.data ?? [] : []), [mode, suggestions.data]);
  const highlights = useMemo(() => openSugg.map((s) => ({ id: s.id, quote: s.quote })), [openSugg]);
  const onApplied = useCallback((saved: Chapter) => {
    qc.setQueryData(bk.chapter(id, n), saved);
    void qc.invalidateQueries({ queryKey: bk.chapters(id) });
    void qc.invalidateQueries({ queryKey: bk.versions(id, n) });
    setLiveWords(null);
    setEditorRev((r) => r + 1); // remount the editor from the server text
  }, [id, n, qc]);

  const c = chapter.data;
  const words = liveWords ?? c?.word_count ?? 0;

  return (
    <div className="flex h-full flex-col">
      <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-rule px-4 py-2 sm:px-5">
        <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[13px] text-body">
          <button type="button" onClick={() => setSheet("binder")} aria-label="Chapters" aria-haspopup="dialog"
            className="-ml-1 mr-1 rounded-[8px] p-1.5 text-muted hover:bg-sheet hover:text-ink md:hidden">
            <ListTree className="h-4 w-4" strokeWidth={1.75} />
          </button>
          <Link href={`/p/${id}`} className="hover:text-ink">{c ? actLabel(c.act) : "…"}</Link>
          <Chevron className="h-3.5 w-3.5 text-muted" />
          <span className="truncate font-semibold text-ink">Chapter {n}</span>
        </nav>
        <Tabs base="chapter-mode" label="Mode" items={MODES} value={mode} onChange={setMode}
          className="flex rounded-[10px] bg-sheet p-0.5"
          tabClassName={(on) => clsx("h-8 rounded-[8px] px-3.5 text-[13px] font-semibold capitalize transition-colors",
            on ? "bg-paper text-ink shadow-[0_1px_2px_rgba(20,19,26,0.08)]" : "text-body hover:text-ink")} />
        <div className="flex items-center gap-3 text-[13px] sm:gap-4">
          <label className="hidden items-center gap-2 text-[13px] text-body md:flex" title="Quiet mode: suggestions wait 8 s after you stop typing, or until you ask (Ctrl+Shift+E)">
            <Switch label="Quiet mode" checked={quiet} onChange={(on) => quietMode.mutate(on)} disabled={!project.data} />
            Quiet
          </label>
          <SaveIndicator state={save} />
          <span className="hidden text-body sm:inline"><span className="font-semibold text-ink">{fmt(words)}</span> / {fmt(c?.target_words ?? 0)}</span>
          {mode === "revise" && c && (
            <button type="button" onClick={() => setSheet("suggestions")} aria-label="Editor suggestions" aria-haspopup="dialog"
              className="rounded-[8px] p-1.5 text-gall hover:bg-wash xl:hidden">
              <Sparkles className="h-4 w-4" strokeWidth={1.75} />
            </button>
          )}
          <button type="button" onClick={() => setSheet("agents")} aria-label="Chapter agents" aria-haspopup="dialog"
            className="rounded-[8px] p-1.5 text-muted hover:bg-sheet hover:text-ink 2xl:hidden">
            <Bot className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <div className="hidden md:flex">
          <Binder projectId={id} chapters={rows} current={n} open={binderOpen} onToggle={() => setBinderOpen((o) => !o)} beforeDelete={flush} />
        </div>
        <div {...tabPanelProps("chapter-mode", mode)} className="min-w-0 flex-1 overflow-y-auto outline-none">
          <div className="mx-auto w-full max-w-[680px] px-4 pt-8 sm:px-6 sm:pt-14">
            {chapter.isLoading && <Skeleton className="h-12 w-2/3" />}
            {chapter.error instanceof ApiError && chapter.error.notFound && (
              <p className="text-[14px] text-body">This chapter doesn&apos;t exist. <Link className="underline" href={`/p/${id}`}>Back to the manuscript</Link></p>
            )}
            {chapter.error && !(chapter.error instanceof ApiError && chapter.error.notFound) && (
              <QueryError title="Couldn't load this chapter." error={chapter.error} onRetry={() => void chapter.refetch()} />
            )}
            {c && (
              <div key={c.id}>
                <TitleField c={c} onSave={(title) => queue({ title })} />
                <p className="mb-10 mt-3 flex items-center gap-2 text-[13px] text-body">
                  <StatusDot status={c.status} /> {c.status}{c.pov && <> · {c.pov}</>}
                </p>
                {mode === "plan" && <PlanFields id={id} c={c} queue={queue} />}
                {mode === "revise" && <ChapterFindings id={id} n={n} />}
                {/* Kept mounted in Plan mode so unsaved prose never resets. */}
                <div className={mode === "plan" ? "hidden" : undefined}>
                  <ProseEditor key={editorRev} initialDoc={c.doc} initialText={c.text} onChange={onEditorChange}
                    highlights={highlights} activeHighlight={activeSugg} onHighlightClick={setActiveSugg} />
                </div>
              </div>
            )}
          </div>
        </div>
        {mode === "revise" && c && (
          <SuggestionsPanel id={id} n={n} items={openSugg} activeId={activeSugg} onActive={setActiveSugg}
            beforeAction={flush} onApplied={onApplied} quiet={quiet} typedAt={typedAt} requestTick={suggestTick} />
        )}
        <div className="hidden 2xl:flex"><ChapterAgentPanel projectId={id} chapter={n} /></div>
      </div>

      <Drawer open={sheet === "binder"} onClose={() => setSheet(null)} side="left" label="Chapters" showClose={false} width="w-[232px]">
        <Binder projectId={id} chapters={rows} current={n} open onToggle={() => setSheet(null)} beforeDelete={flush} />
      </Drawer>
      <Drawer open={sheet === "suggestions" && mode === "revise" && !!c} onClose={() => setSheet(null)} side="bottom" label="Editor suggestions">
        <SuggestionsPanel id={id} n={n} items={openSugg} activeId={activeSugg} onActive={setActiveSugg}
          beforeAction={flush} onApplied={onApplied} inDrawer quiet={quiet} typedAt={typedAt} requestTick={suggestTick} />
      </Drawer>
      <Drawer open={sheet === "agents"} onClose={() => setSheet(null)} side="right" label="Chapter agents" width="w-[min(360px,92vw)]">
        <ChapterAgentPanel projectId={id} chapter={n} />
      </Drawer>
    </div>
  );
}

function SaveIndicator({ state }: { state: SaveState }) {
  if (state === "idle") return null;
  if (state === "error") return <span className="text-fail">Not saved</span>;
  if (state === "saved") return <span className="flex items-center gap-1 text-muted"><Check className="h-3.5 w-3.5" strokeWidth={1.75} /> Saved</span>;
  return <span className="flex items-center gap-1 text-muted"><Loader2 className="h-3.5 w-3.5 animate-spin" strokeWidth={1.75} /> Saving</span>;
}

function TitleField({ c, onSave }: { c: Chapter; onSave: (title: string) => void }) {
  const [title, setTitle] = useState(c.title);
  return (
    <input
      aria-label="Chapter title"
      value={title}
      placeholder="Untitled chapter"
      onChange={(e) => { setTitle(e.target.value); onSave(e.target.value); }}
      className="w-full bg-transparent font-prose text-[34px] sm:text-[44px] font-medium leading-[1.1] tracking-[-0.01em] text-ink outline-none placeholder:text-rule-strong"
    />
  );
}

/** The latest finished draft's beat check, if the chapter has been drafted beat by beat. */
function useBeatReport(id: string, n: number): BeatReport | null {
  const runs = useQuery({ queryKey: ["p", id, "run", "beat-report", n], queryFn: () => agentsApi.runs(id, n) });
  const draft = (runs.data ?? []).find((r: Run) => r.task === "draft" && r.status === "done" && r.output?.beat_report);
  return (draft?.output.beat_report as BeatReport | undefined) ?? null;
}

function BeatCheck({ report }: { report: BeatReport }) {
  const pct = (x: number) => `${Math.round(x * 100)}%`;
  return (
    <div className="mt-6 border-t border-rule pt-4">
      <p className="label">Beat check · {pct(report.mean_coverage)} covered · {report.words} of {report.target_words} words</p>
      <ol className="mt-2 space-y-1.5">
        {report.beats.map((b) => (
          <li key={b.beat} className="grid h-8 grid-cols-[24px_1fr_auto] items-center gap-3 text-[13px]">
            <span className="text-muted">{b.beat}</span>
            <span className="truncate text-body">{b.text}</span>
            <span className={clsx("whitespace-nowrap", b.coverage < 0.5 ? "text-fail" : "text-body")}>
              {pct(b.coverage)} covered · {b.words}/{b.budget} words
              {Math.abs(b.error) > 0.2 && <span className="text-muted"> ({b.error > 0 ? "+" : ""}{Math.round(b.error * 100)}%)</span>}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function PlanFields({ id, c, queue }: { id: string; c: Chapter; queue: (p: ChapterPatch) => void }) {
  const [synopsis, setSynopsis] = useState(c.synopsis);
  const [pov, setPov] = useState(c.pov);
  const [status, setStatus] = useState(c.status);
  const [target, setTarget] = useState(String(c.target_words));
  const [beats, setBeats] = useState<Beat[]>(c.beats ?? []);
  const setBeatsAndSave = (b: Beat[]) => { setBeats(b); queue({ beats: b }); };
  const report = useBeatReport(id, c.number);

  return (
    <div className="space-y-8 pb-24">
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Point of view"><Input value={pov} onChange={(e) => { setPov(e.target.value); queue({ pov: e.target.value }); }} placeholder="Whose eyes?" /></Field>
        <Field label="Status">
          <Select aria-label="Status" value={status} onChange={(v) => { setStatus(v); queue({ status: v }); }} className="w-full"
            options={["planned", "drafting", "drafted", "revising", "final"].map((s) => ({ value: s, label: s, icon: <StatusDot status={s} /> }))} />
        </Field>
        <Field label="Target words"><Input inputMode="numeric" value={target} onChange={(e) => {
          const v = e.target.value.replace(/\D/g, ""); setTarget(v); if (v) queue({ target_words: Number(v) });
        }} /></Field>
      </div>
      <Field label="Synopsis">
        <Textarea value={synopsis} rows={4} className="font-prose text-[17px]" placeholder="What happens, and what changes?"
          onChange={(e) => { setSynopsis(e.target.value); queue({ synopsis: e.target.value }); }} />
      </Field>
      <div>
        <p className="mb-2 text-[12px] font-semibold text-ink">Beats</p>
        <ol className="space-y-2">
          {beats.map((b, i) => (
            <li key={i} className="flex items-center gap-3">
              <span className="w-5 text-right text-[13px] text-muted">{i + 1}</span>
              <Input value={beatText(b)} onChange={(e) => setBeatsAndSave(beats.map((x, j) => (
                j === i ? (typeof x === "string" ? e.target.value : { ...x, text: e.target.value }) : x)))} />
              <Input aria-label={`Words for beat ${i + 1}`} inputMode="numeric" className="w-24 shrink-0" placeholder="words"
                value={beatWords(b) ?? ""} onChange={(e) => {
                  const v = e.target.value.replace(/\D/g, "");
                  setBeatsAndSave(beats.map((x, j) => (j === i ? { text: beatText(x), words: v ? Number(v) : null } : x)));
                }} />
              <button type="button" aria-label={`Remove beat ${i + 1}`} onClick={() => setBeatsAndSave(beats.filter((_, j) => j !== i))}
                className="rounded-[8px] p-2 text-muted hover:bg-sheet hover:text-ink"><X className="h-4 w-4" strokeWidth={1.75} /></button>
            </li>
          ))}
        </ol>
        <Button variant="ghost" size="sm" className="mt-2" onClick={() => setBeatsAndSave([...beats, ""])}>
          <Plus className="h-3.5 w-3.5" strokeWidth={1.75} /> Add beat
        </Button>
        {report && <BeatCheck report={report} />}
      </div>
    </div>
  );
}

function ChapterFindings({ id, n }: { id: string; n: number }) {
  const q = useQuery({ queryKey: bk.continuity(id, n), queryFn: () => bookApi.continuity(id, n), staleTime: 0 });
  const findings = q.data?.findings ?? [];
  return (
    <section className="mb-10 border-y border-rule py-4">
      <div className="flex items-center justify-between">
        <p className="label">Continuity in this chapter</p>
        <Link href={`/p/${id}/continuity`} className="text-[12px] text-body hover:text-ink">All findings</Link>
      </div>
      {q.isLoading && <Skeleton className="mt-3 h-10" />}
      {q.data && findings.length === 0 && <p className="mt-3 text-[13px] text-body">Nothing to flag. The Codex and this chapter agree.</p>}
      {findings.length > 0 && <ul className="mt-1">{findings.map((f) => <FindingRow key={f.key} projectId={id} finding={f} compact />)}</ul>}
    </section>
  );
}
