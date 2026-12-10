"use client";

import { MutationCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { AuthGate } from "@/components/auth-gate";
import { Toaster, useToast } from "@/components/ui/toast";
import { friendlyError } from "@/lib/errors";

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
