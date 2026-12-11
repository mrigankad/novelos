"use client";

import { AudioStudio } from "@/components/audio/audio-studio";
import { useRouteParams } from "@/lib/route-params";

export default function AudioPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]", params);
  return <AudioStudio projectId={id} />;
}
