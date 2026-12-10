"use client";

import { MutationCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { AuthGate } from "@/components/auth-gate";
import { Toaster, useToast } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";

/**
 * Plain-language version of a failed write. Server details (already readable via
 * formatDetail) are kept for 4xx; 5xx and network failures get a fixed sentence
 * so stack traces never reach the toast.
 */
export function friendlyError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 401 || e.status === 403) return "You don't have access to do that.";
    if (e.status === 404) return "That no longer exists. Refresh and try again.";
    if (e.status >= 500) return "The server hit a problem. Try again in a moment.";
    return e.message || "That didn't work. Try again.";
  }
  if (e instanceof TypeError) return "Can't reach the server. Check that Novel OS is still running.";
  if (e instanceof Error && e.message) return e.message;
  return "Something went wrong. Try again.";
}

export default function Providers({ children }: { children: ReactNode }) {
  return (
    <Toaster>
      <QueryProvider>
        <AuthGate>{children}</AuthGate>
      </QueryProvider>
    </Toaster>
  );
}

/** Built inside Toaster so failed mutations can toast. Mutations opt out with meta: { silent: true }. */
function QueryProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { staleTime: 15_000, refetchOnWindowFocus: false, retry: 1 },
        },
        mutationCache: new MutationCache({
          onError: (error, _vars, _ctx, mutation) => {
            if (mutation.meta?.silent) return;
            toast(friendlyError(error), "error");
          },
        }),
      }),
  );
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
