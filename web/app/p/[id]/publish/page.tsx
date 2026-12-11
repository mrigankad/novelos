"use client";

import { Launch } from "@/components/publish/launch";
import { useRouteParams } from "@/lib/route-params";

export default function PublishPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  return <Launch projectId={id} />;
}
