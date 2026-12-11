"use client";

import { MediaLibrary } from "@/components/publish/media-library";
import { useRouteParams } from "@/lib/route-params";

export default function MediaPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  return <MediaLibrary projectId={id} />;
}
