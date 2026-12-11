"use client";

import { CoverStudio } from "@/components/publish/cover-studio";
import { useRouteParams } from "@/lib/route-params";

export default function CoverPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  return <CoverStudio projectId={id} />;
}
