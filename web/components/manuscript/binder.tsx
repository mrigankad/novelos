"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { PanelLeftClose, PanelLeftOpen, Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { StatusDot } from "@/components/manuscript/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { useToast } from "@/components/ui/toast";
import { actLabel, bk, bookApi, type ChapterRow } from "@/lib/api/book";

export function Binder({
  projectId, chapters, current, open, onToggle, beforeDelete,
}: {
  projectId: string;
  chapters: ChapterRow[];
  current: number;
  open: boolean;
  onToggle: () => void;
  /** Called before a delete so the open chapter can flush unsaved edits first. */
  beforeDelete?: () => Promise<void> | void;
}) {
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const acts = [...new Set(chapters.map((c) => c.act))].sort((a, b) => a - b);

  const rename = useMutation({
    mutationFn: ({ n, title }: { n: number; title: string }) => bookApi.updateChapter(projectId, n, { title }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: bk.chapters(projectId) });
      void qc.invalidateQueries({ queryKey: ["p", projectId, "chapter"] });
    },
    onError: (e) => toast(`Couldn't rename: ${String(e)}`, "error"),
  });

  const remove = useMutation({
    mutationFn: async (n: number) => {
      await beforeDelete?.();
      await bookApi.deleteChapter(projectId, n);
      return n;
    },
    onSuccess: (n) => {
      qc.removeQueries({ queryKey: bk.chapter(projectId, n) });
      void qc.invalidateQueries({ queryKey: ["p", projectId, "chapter"] });
      void qc.invalidateQueries({ queryKey: ["p", projectId, "codex", "continuity"] });
      toast("Chapter deleted", "success");
      // Chapters after the deleted one shift down a number, so the open URL may need to move.
      if (n < current) {
        router.replace(`/p/${projectId}/write/${current - 1}`);
      } else if (n === current) {
        if (chapters.some((c) => c.number > n)) router.replace(`/p/${projectId}/write/${n}`);
        else if (n > 1) router.replace(`/p/${projectId}/write/${n - 1}`);
        else router.replace(`/p/${projectId}`);
      }
    },
    onError: (e) => toast(`Couldn't delete: ${String(e)}`, "error"),
  });

  if (!open) {
    return (
      <div className="shrink-0 border-r border-rule p-2">
        <button type="button" onClick={onToggle} aria-label="Show chapters" className="rounded-[8px] p-2 text-muted hover:bg-sheet hover:text-ink">
          <PanelLeftOpen className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>
    );
  }
  return (
    <nav aria-label="Chapters" className="w-[232px] shrink-0 overflow-y-auto border-r border-rule px-3 py-4">
      <div className="mb-3 flex items-center justify-between px-2">
        <span className="label">Binder</span>
        <button type="button" onClick={onToggle} aria-label="Hide chapters" className="rounded-[8px] p-1.5 text-muted hover:bg-sheet hover:text-ink">
          <PanelLeftClose className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>
      {acts.map((act) => (
        <div key={act} className="mb-4">
          <p className="px-2 pb-1 text-[12px] font-semibold text-body">{actLabel(act)}</p>
          {chapters.filter((c) => c.act === act).map((c) => (
            <ChapterItem key={c.id} projectId={projectId} chapter={c} active={c.number === current}
              onRename={(title) => rename.mutate({ n: c.number, title })}
              onDelete={() => remove.mutate(c.number)} deleting={remove.isPending} />
          ))}
        </div>
      ))}
    </nav>
  );
}

function ChapterItem({
  projectId, chapter: c, active, onRename, onDelete, deleting,
}: {
  projectId: string;
  chapter: ChapterRow;
  active: boolean;
  onRename: (title: string) => void;
  onDelete: () => void;
  deleting: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(c.title);
  const [confirming, setConfirming] = useState(false);
  // Enter, Escape and the blur that follows unmounting the input must not each commit.
  const editingRef = useRef(false);

  // Click-again confirmation resets after a few seconds.
  useEffect(() => {
    if (!confirming) return;
    const t = setTimeout(() => setConfirming(false), 4000);
    return () => clearTimeout(t);
  }, [confirming]);

  const startEdit = () => {
    setDraft(c.title);
    editingRef.current = true;
    setEditing(true);
  };
  const finish = (save: boolean) => {
    if (!editingRef.current) return;
    editingRef.current = false;
    setEditing(false);
    const next = draft.trim();
    if (save && next !== c.title) onRename(next);
  };

  if (editing) {
    return (
      <div className="px-1 py-1">
        <Input aria-label={`Rename chapter ${c.number}`} value={draft} placeholder="Untitled" autoFocus
          onFocus={(e) => e.currentTarget.select()}
          className="text-[13px]"
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => finish(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter") { e.preventDefault(); finish(true); }
            if (e.key === "Escape") { e.preventDefault(); finish(false); }
          }} />
      </div>
    );
  }

  return (
    <div className="group flex items-center gap-1">
      <Link href={`/p/${projectId}/write/${c.number}`}
        className={clsx("flex min-w-0 flex-1 items-center gap-2.5 rounded-[8px] px-2 py-1.5 text-[13px]",
          active ? "bg-sheet font-semibold text-ink" : "text-body hover:bg-sheet hover:text-ink")}>
        <StatusDot status={c.status} />
        <span className="w-4 shrink-0 text-muted">{c.number}</span>
        <span className="truncate">{c.title || "Untitled"}</span>
      </Link>
      <div className="flex shrink-0 items-center opacity-100 md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100">
        {confirming ? (
          <Button size="sm" variant="danger" className="h-7 px-2 text-[12px]" disabled={deleting}
            aria-label={`Confirm delete chapter ${c.number}`}
            onClick={() => { setConfirming(false); onDelete(); }}>
            Click again to confirm
          </Button>
        ) : (
          <>
            <button type="button" aria-label={`Rename chapter ${c.number}`} onClick={startEdit}
              className="rounded-[8px] p-1.5 text-muted hover:bg-sheet hover:text-ink">
              <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
            <button type="button" aria-label={`Delete chapter ${c.number}`} onClick={() => setConfirming(true)}
              className="rounded-[8px] p-1.5 text-muted hover:bg-sheet hover:text-fail">
              <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </>
        )}
      </div>
    </div>
  );
}
