"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ProgressBar, fmt } from "@/components/manuscript/bits";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { useToast } from "@/components/ui/toast";
import { projectsApi, qk } from "@/lib/api";
import {
  IMPORT_ACCEPT, type ImportReport, type ImportRun, MAX_IMPORT_BYTES, transferApi,
} from "@/lib/api/transfer";
import { DropZone } from "@/components/transfer/import-sheet";

const TERMINAL = ["done", "failed", "cancelled"];

export function stepLabel(run: ImportRun | undefined): string {
  const o = run?.output;
  if (!o?.step) return "Starting the import";
  if (o.step === "chapters") return "Writing the chapters";
  if (o.step === "codex") return "Finding characters, places and things for the Codex";
  return `Recording facts from chapter ${Math.min((o.done ?? 0) + 1, o.total ?? 1)} of ${o.total ?? 1}`;
}

/**
 * Shown on the empty library. Drop a manuscript, check the chapter split, confirm, then one
 * tracked job writes the chapters, runs Codex extraction and records memory facts.
 */
export function FirstRunImport({ onSample, sampling }: { onSample: () => void; sampling: boolean }) {
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [title, setTitle] = useState("");
  const [job, setJob] = useState<{ projectId: string; runId: string } | null>(null);

  const preview = useMutation({
    mutationFn: (f: File) => transferApi.preview(f),
    onSuccess: (r) => { setReport(r); setTitle(r.title); },
    onError: (e) => { setFile(null); toast(String(e instanceof Error ? e.message : e), "error"); },
  });
  const start = useMutation({
    mutationFn: () => transferApi.startImport(file!, { title: title.trim() }),
    onSuccess: (r) => setJob({ projectId: r.project.id, runId: r.run_id }),
    onError: (e) => toast(String(e instanceof Error ? e.message : e), "error"),
  });
  // Retry re-imports the same file into a new book: the failed book is removed first.
  const retry = useMutation({
    mutationFn: async () => {
      if (job) await projectsApi.remove(job.projectId);
      return transferApi.startImport(file!, { title: title.trim() });
    },
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: qk.projects });
      setJob({ projectId: r.project.id, runId: r.run_id });
    },
    onError: (e) => toast(String(e instanceof Error ? e.message : e), "error"),
  });
  const discard = useMutation({
    mutationFn: () => projectsApi.remove(job!.projectId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.projects });
      setJob(null);
      reset();
    },
    onError: (e) => toast(String(e instanceof Error ? e.message : e), "error"),
  });

  const run = useQuery({
    queryKey: ["p", job?.projectId ?? "none", "run", "import", job?.runId ?? "none"],
    queryFn: () => transferApi.importRun(job!.projectId, job!.runId),
    enabled: !!job,
    refetchInterval: (q) => (TERMINAL.includes(q.state.data?.status ?? "") ? false : 1000),
  });
  const status = run.data?.status;
  const errors = run.data?.output?.errors ?? [];

  // A clean import goes straight into the book. Partial failures stay on screen so the
  // author can read what the model missed before opening it.
  useEffect(() => {
    if (status === "done" && job && errors.length === 0) {
      void qc.invalidateQueries({ queryKey: qk.projects });
      router.push(`/p/${job.projectId}`);
    }
  }, [status, errors.length, job, qc, router]);

  const choose = (f: File) => {
    if (f.size > MAX_IMPORT_BYTES) { toast("That file is over 25 MB", "error"); return; }
    setFile(f);
    setReport(null);
    preview.mutate(f);
  };
  const reset = () => { setFile(null); setReport(null); setTitle(""); };

  const n = report?.chapters.length ?? 0;
  const panel = "rounded-[16px] border border-rule bg-paper p-6 sm:p-8";

  if (job) {
    const finished = TERMINAL.includes(status ?? "");
    const stopped = status === "failed" || status === "cancelled";
    const o = run.data?.output;
    return (
      <section aria-label="Import progress" className={panel}>
        <p className="font-display text-[22px] font-bold tracking-[-0.02em] text-ink">
          {stopped ? "The import stopped" : status === "done" ? "Your book is ready" : "Setting up your book"}
        </p>
        {!stopped && (
          <>
            <p className="mt-2 text-[14px] text-body">{stepLabel(run.data)}</p>
            <ProgressBar className="mt-4" value={o?.step === "facts" ? (o.done ?? 0) : 0}
              max={o?.step === "facts" ? (o.total ?? 1) : 1} />
          </>
        )}
        {stopped && (
          <p className="mt-2 text-[14px] text-fail">
            {run.data?.error || (status === "cancelled" ? "The import was stopped." : "Something went wrong.")}
          </p>
        )}
        {finished && !stopped && (
          <p className="mt-3 text-[13px] text-body">
            {fmt(o?.chapters ?? 0)} chapters · {fmt(o?.proposals ?? 0)} Codex proposals · {fmt(o?.facts ?? 0)} facts
          </p>
        )}
        {errors.length > 0 && (
          <ul className="mt-4 space-y-1.5 text-[13px] text-body">
            {errors.map((e) => <li key={e}>{e}</li>)}
          </ul>
        )}
        {status === "done" && job && (
          <Button className="mt-6" onClick={() => router.push(`/p/${job.projectId}`)}>Open the book</Button>
        )}
        {stopped && job && (
          <div className="mt-6 flex flex-wrap gap-2">
            <Button onClick={() => retry.mutate()} disabled={retry.isPending || discard.isPending || !file}>
              {retry.isPending ? "Retrying…" : "Retry"}
            </Button>
            <Button variant="ghost" onClick={() => discard.mutate()} disabled={retry.isPending || discard.isPending}>
              Delete
            </Button>
          </div>
        )}
      </section>
    );
  }

  if (report) {
    return (
      <section aria-label="Check the split" className={panel}>
        <p className="font-display text-[22px] font-bold tracking-[-0.02em] text-ink">Check the split</p>
        <p className="mt-2 text-[14px] text-body">
          {n} chapter{n === 1 ? "" : "s"} from {file?.name}. Nothing is saved until you confirm.
        </p>
        <div className="mt-6 max-w-md">
          <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        </div>
        <ol className="mt-6 max-h-72 overflow-y-auto">
          {report.chapters.map((c) => (
            <li key={c.number} className="flex h-8 items-center gap-3 border-b border-rule">
              <span className="w-6 shrink-0 text-right text-[12px] tabular-nums text-muted">{c.number}</span>
              <span className="min-w-0 flex-1 truncate text-[14px] text-ink">{c.title}</span>
              <span className="shrink-0 text-[12px] tabular-nums text-body">{fmt(c.words)}</span>
            </li>
          ))}
        </ol>
        <p className="mt-3 flex items-center gap-2 text-[12px] text-muted">
          <FileText className="h-3.5 w-3.5" strokeWidth={1.75} />{fmt(report.words)} words
        </p>
        <div className="mt-6 flex flex-wrap gap-2">
          <Button onClick={() => start.mutate()} disabled={!n || start.isPending}>
            {start.isPending ? "Starting…" : `Import ${n} chapter${n === 1 ? "" : "s"}`}
          </Button>
          <Button variant="ghost" onClick={reset}>Choose another file</Button>
        </div>
      </section>
    );
  }

  return (
    <section aria-label="Start your book" className={panel}>
      <p className="font-display text-[22px] font-bold tracking-[-0.02em] text-ink">Start with your manuscript</p>
      <p className="mt-2 max-w-xl text-[14px] leading-relaxed text-body">
        Drop a Word, Markdown, text or EPUB file. Novel OS splits it into chapters, proposes Codex entries for
        the people and places it finds, and records facts per chapter. You see the split before anything is saved.
      </p>
      <div className="mt-6">
        <DropZone accept={IMPORT_ACCEPT} busy={preview.isPending} onFile={choose}
          label={file ? file.name : "Drop your manuscript here"} hint="Up to 25 MB" />
      </div>
      <p className="mt-5 text-[13px] text-body">
        No manuscript yet?{" "}
        <button type="button" onClick={onSample} disabled={sampling} className="font-semibold text-ink underline underline-offset-4 disabled:opacity-50">
          {sampling ? "Opening the sample…" : "Open the sample book"}
        </button>
      </p>
    </section>
  );
}
