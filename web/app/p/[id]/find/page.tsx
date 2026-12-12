"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { FindReplace } from "@/components/manuscript/find-replace";
import { useRouteParams } from "@/lib/route-params";

/** /p/<id>/find, optionally ?q=<find>&r=<replace> (used after a Codex rename). */
export default function FindPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = useRouteParams("/p/[id]/find", params);
  return <Suspense><Screen id={id} /></Suspense>;
}

function Screen({ id }: { id: string }) {
  const search = useSearchParams();
  const q = search.get("q") ?? "";
  const r = search.get("r") ?? "";
  return <FindReplace key={`${q}\n${r}`} id={id} query={q} replacement={r} />;
}
