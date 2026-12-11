"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Select } from "@/components/ui/select";
import { useToast } from "@/components/ui/toast";
import { projectsApi, qk, type Project } from "@/lib/api";

/** Best-of-N drafting: how many candidates the Scribe writes per beat (saved on the book's bible). */
export function DraftCandidates({ id, project }: { id: string; project: Project }) {
  const qc = useQueryClient();
  const toast = useToast();
  const current = Number(project.bible?.draft_candidates ?? 2);
  const save = useMutation({
    mutationFn: (n: number) => projectsApi.setDraftCandidates(id, n),
    onMutate: async (n) => {
      const prev = qc.getQueryData<Project>(qk.project(id));
      if (prev) qc.setQueryData<Project>(qk.project(id), { ...prev, bible: { ...prev.bible, draft_candidates: n } });
      return { prev };
    },
    onSuccess: (p) => qc.setQueryData(qk.project(id), p),
    onError: (e, _n, ctx) => {
      if (ctx?.prev) qc.setQueryData(qk.project(id), ctx.prev);
      toast(String(e), "error");
    },
  });
  return (
    <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2">
      <label htmlFor="draft-candidates" className="text-[13px] font-semibold text-ink">Draft candidates per beat</label>
      <Select<number> id="draft-candidates" aria-label="Draft candidates per beat" size="sm" value={current}
        disabled={save.isPending} onChange={(n) => save.mutate(n)} className="w-40"
        options={[1, 2, 3, 4].map((n) => ({ value: n, label: n === 2 ? "2 (default)" : n === 1 ? "1 (no rerank)" : String(n) }))} />
      <p className="text-[13px] text-body">Each extra candidate adds one model call per beat.</p>
    </div>
  );
}
