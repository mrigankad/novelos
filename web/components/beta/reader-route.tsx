"use client";

import Reader from "@/components/beta/reader";
import { useRouteParams } from "@/lib/route-params";

export function ReaderRoute({ params }: { params: Promise<{ token: string }> }) {
  const { token } = useRouteParams("/read/[token]", params);
  return <Reader token={token} />;
}
