"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { AlertTriangle, X } from "lucide-react";
import { ArrowAgain } from "@/components/ui/arrows";
import { Button } from "@/components/ui/button";
import { settingsApi, type Reachability } from "@/lib/api/settings";
import { openLogsFolder } from "@/lib/desktop";

export type EngineNoticeState = { kind: "error"; message: string } | { kind: "restarted" };

const BAR = "flex flex-wrap items-center gap-3 border-b border-rule bg-sheet px-4 py-2.5 text-[13px] text-ink sm:px-8";

/**
 * Persistent notice for the engine. An error is shown until dismissed; a restart is announced so
 * the writer knows the app recovered and what to check. Logs are one click away.
 */
export function EngineNotice({ notice, onDismiss }: { notice: EngineNoticeState; onDismiss: () => void }) {
  const failed = notice.kind === "error";
  return (
    <div role="alert" className={BAR}>
      <AlertTriangle className={failed ? "h-4 w-4 shrink-0 text-fail" : "h-4 w-4 shrink-0 text-body"} strokeWidth={1.75} aria-hidden />
      <p className="min-w-0 flex-1">
        {failed
          ? <>The engine stopped. {notice.message}</>
          : <>The engine restarted unexpectedly. Check your last few changes. Open the logs if it happens again.</>}
      </p>
      <Button variant="secondary" size="sm" onClick={() => void openLogsFolder()}>Open logs</Button>
      <button type="button" onClick={onDismiss} aria-label="Dismiss this notice"
        className="rounded-[8px] p-1.5 text-muted hover:bg-paper hover:text-ink">
        <X className="h-4 w-4" strokeWidth={1.75} />
      </button>
    </div>
  );
}

/**
 * Shown when the last Test action on a connection failed because no provider could be reached.
 * It reads the engine's record of those tests. Nothing here pings the internet.
 */
export function OfflineBanner() {
  const { data } = useQuery<Reachability>({
    queryKey: ["settings", "reachability"],
    queryFn: settingsApi.reachability,
    refetchInterval: 60_000,
    retry: false,
  });
  if (data?.state !== "unreachable") return null;
  return (
    <div role="status" className={BAR}>
      <ArrowAgain className="h-4 w-4 shrink-0 text-body" />
      <p className="min-w-0 flex-1">
        No model provider answered at its last test. Check your network, or that your local model server is running.
      </p>
      <Link href="/settings/connections" className="font-semibold text-ink underline underline-offset-4">Open Connections</Link>
    </div>
  );
}
