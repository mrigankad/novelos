"use client";

import type { ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/page";
import { friendlyError } from "@/lib/errors";

type Props<T> = {
  /** A React Query result (or anything with the same fields). */
  query: Pick<UseQueryResult<T, unknown>, "data" | "error" | "isError" | "isLoading" | "refetch">;
  /** Treat the loaded data as "nothing here yet". */
  isEmpty?: (data: T) => boolean;
  /** Shown when loaded data is empty. */
  empty?: ReactNode;
  /** Loading placeholder. Defaults to three bars. */
  skeleton?: ReactNode;
  /** Heading for the error state. */
  errorTitle?: string;
  children: (data: T) => ReactNode;
};

/**
 * The four states every data screen has: loading, error (with Retry), empty, data.
 * A failed refetch with data already on screen keeps showing the data.
 */
export function QueryState<T>({ query, isEmpty, empty, skeleton, errorTitle = "Couldn't load this.", children }: Props<T>) {
  const { data, error, isError, isLoading, refetch } = query;
  if (data === undefined) {
    if (isError) return <QueryError title={errorTitle} error={error} onRetry={() => void refetch()} />;
    if (isLoading) return <>{skeleton === undefined ? <DefaultSkeleton /> : skeleton}</>;
    return <>{empty ?? null}</>;
  }
  if (isEmpty?.(data)) return <>{empty ?? null}</>;
  return <>{children(data)}</>;
}

function DefaultSkeleton() {
  return <div className="space-y-2" aria-busy="true"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10 w-2/3" /></div>;
}

export function QueryError({ title, error, onRetry }: { title: string; error: unknown; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-4 gap-y-2 py-4">
      <div className="min-w-0 flex-1">
        <p className="text-[14px] font-semibold text-fail">{title}</p>
        <p className="mt-0.5 text-[13px] text-body">{friendlyError(error)}</p>
      </div>
      <Button variant="secondary" size="sm" onClick={onRetry}>Retry</Button>
    </div>
  );
}
