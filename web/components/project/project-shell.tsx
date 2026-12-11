"use client";

import type { ReactNode } from "react";
import { useProjectEvents } from "@/lib/events";
import { useRouteParams } from "@/lib/route-params";

/** Everything under /p/[id] stays live: server events invalidate cached queries. */
export function ProjectShell({ children, params }: { children: ReactNode; params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  useProjectEvents(id);
  return children;
}
