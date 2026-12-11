"use client";

import MemoryScreen from "@/components/agents/memory-screen";
import { useRouteParams } from "@/lib/route-params";

export default function MemoryPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  return <MemoryScreen projectId={id} />;
}
