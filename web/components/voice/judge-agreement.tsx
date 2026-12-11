"use client";

import { useQuery } from "@tanstack/react-query";
import { voiceApi, voiceKeys, type JudgeAgreement as Agreement } from "@/lib/api/voice";
import { friendlyError } from "@/lib/errors";

/** Below this many judged decisions the rate says more about luck than about the judge. */
export const MIN_JUDGE_DECISIONS = 5;

export function JudgeAgreement({ projectId }: { projectId: string }) {
  const q = useQuery({ queryKey: voiceKeys.judge(projectId), queryFn: () => voiceApi.judgeAgreement(projectId), retry: false });
  return <JudgeAgreementStat agreement={q.data} failed={q.isError ? friendlyError(q.error) : undefined} />;
}

/** One small stat: how often the judge's preference matched the author's accept or reject. */
export function JudgeAgreementStat({ agreement, failed }: { agreement?: Agreement; failed?: string }) {
  const n = agreement?.judged ?? 0;
  const rate = agreement?.agreement_rate;
  return (
    <div className="border-t border-rule pt-4">
      <p className="label">Judge agreement</p>
      {failed ? (
        <p className="mt-1 text-[13px] text-fail">Couldn&apos;t load judge agreement. {failed}</p>
      ) : agreement && n >= MIN_JUDGE_DECISIONS && rate != null ? (
        <p className="mt-1 text-[14px] text-ink">
          Judge agrees with you <span className="font-display text-[20px] font-bold tabular-nums">{Math.round(rate * 100)}%</span>{" "}
          <span className="text-[13px] text-body">({n} decisions)</span>
        </p>
      ) : (
        <p className="mt-1 text-[13px] text-body">
          Not enough decisions yet. The judge&apos;s agreement appears after {MIN_JUDGE_DECISIONS} accepted or rejected revisions
          {agreement ? ` (${n} so far)` : ""}.
        </p>
      )}
    </div>
  );
}
