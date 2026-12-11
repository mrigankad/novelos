"use client";

import { useQuery } from "@tanstack/react-query";
import { FindingRow, SEVERITY_LABEL } from "@/components/manuscript/findings";
import { RulingsList } from "@/components/manuscript/rulings";
import { EmptyState, Page, PageHeader, Skeleton } from "@/components/ui/page";
import { QueryState } from "@/components/ui/query-state";
import { bk, bookApi, type Severity } from "@/lib/api/book";
import { useRouteParams } from "@/lib/route-params";

const SEVERITIES = ["critical", "warning", "info"] as Severity[];

export default function ContinuityPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  const q = useQuery({ queryKey: bk.continuity(id), queryFn: () => bookApi.continuity(id), staleTime: 0 });

  return (
    <Page>
      <PageHeader eyebrow="Guardian" title="Continuity"
        description="Deterministic checks of the manuscript against the Codex and plot threads. Mark a finding intentional and every agent learns the ruling." />

      <QueryState query={q} errorTitle="Couldn't load the continuity report." skeleton={<Skeleton className="mt-8 h-40" />}>
        {(report) => {
          const findings = report.findings;
          const groups = SEVERITIES.filter((s) => findings.some((f) => f.severity === s));
          return (
            <>
              <div className="mt-8 flex gap-10 border-y border-rule py-5">
                {SEVERITIES.map((s) => (
                  <div key={s}>
                    <p className="font-display text-[28px] font-bold tracking-[-0.02em]">{report.counts[s]}</p>
                    <p className="text-[13px] text-body">{SEVERITY_LABEL[s].toLowerCase()}</p>
                  </div>
                ))}
              </div>
              {findings.length === 0 && (
                <div className="mt-10"><EmptyState title="All clear" body="Nothing in the manuscript contradicts the Codex right now." /></div>
              )}
              {groups.map((s) => (
                <section key={s} className="mt-10">
                  <h2 className="label mb-1">{SEVERITY_LABEL[s]}</h2>
                  <ul>{findings.filter((f) => f.severity === s).map((f) => <FindingRow key={f.key} projectId={id} finding={f} />)}</ul>
                </section>
              ))}
            </>
          );
        }}
      </QueryState>

      <RulingsList projectId={id} />
    </Page>
  );
}
