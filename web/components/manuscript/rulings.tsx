"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Undo2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { bk, bookApi, type Exemption } from "@/lib/api/book";

/** Finding keys look like "dormant_thread:<id>"; the prefix says what kind of finding it was. */
const KIND_LABEL: Record<string, string> = {
  dormant_thread: "Dormant plot thread",
  overdue_thread: "Overdue plot thread",
  never_appeared: "Codex entry never appears",
  absent_character: "Character absent too long",
};

export function kindLabel(key: string): string {
  const kind = key.split(":")[0];
  return KIND_LABEL[kind] ?? kind.replace(/_/g, " ");
}

export function RulingsList({ projectId }: { projectId: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: bk.exemptions(projectId), queryFn: () => bookApi.exemptions(projectId) });

  const undo = useMutation({
    mutationFn: (key: string) => bookApi.unexempt(projectId, key),
    onSuccess: () => {
      toast("Ruling removed. The finding is back in the list.", "success");
      void qc.invalidateQueries({ queryKey: ["p", projectId, "codex", "continuity"] });
      void qc.invalidateQueries({ queryKey: ["p", projectId, "codex", "exemptions"] });
    },
    onError: (e) => toast(`Couldn't undo: ${String(e)}`, "error"),
  });

  const rows: Exemption[] = q.data ?? [];
  if (!rows.length) return null;

  return (
    <section className="mt-12">
      <h2 className="label mb-1">Rulings</h2>
      <p className="mb-2 text-[13px] text-body">Findings you marked intentional. Agents treat these as decisions.</p>
      <ul>
        {rows.map((r) => (
          <li key={r.id} className="flex items-start justify-between gap-4 border-b border-rule py-3 last:border-b-0">
            <div className="min-w-0">
              <p className="text-[14px] text-ink">{kindLabel(r.finding_key)}</p>
              <p className="mt-0.5 text-[13px] text-body">{r.reason || "No reason given"}</p>
            </div>
            <Button variant="ghost" size="sm" disabled={undo.isPending} onClick={() => undo.mutate(r.finding_key)}
              aria-label={`Undo ruling: ${kindLabel(r.finding_key)}`}>
              <Undo2 className="h-3.5 w-3.5" strokeWidth={1.75} /> Undo
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
