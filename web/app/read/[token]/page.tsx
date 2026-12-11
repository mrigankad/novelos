import type { Metadata } from "next";
import { ReaderRoute } from "@/components/beta/reader-route";
import { desktopStaticParams, STATIC_PLACEHOLDER } from "@/lib/desktop-build";

export const metadata: Metadata = { title: "Reading copy", robots: { index: false, follow: false } };

/** Desktop export: /read/<token> is generated once; the real token is read from the URL. */
export function generateStaticParams() {
  return desktopStaticParams([{ token: STATIC_PLACEHOLDER }]);
}

export default function ReadPage({ params }: { params: Promise<{ token: string }> }) {
  return <ReaderRoute params={params} />;
}
