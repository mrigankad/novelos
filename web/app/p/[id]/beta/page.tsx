"use client";

import BetaScreen from "@/components/beta/beta-screen";
import { useRouteParams } from "@/lib/route-params";

export default function BetaPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  return <BetaScreen projectId={id} />;
}
