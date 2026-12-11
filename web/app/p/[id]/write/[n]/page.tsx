import WritePage from "@/components/write/write-page";
import { desktopStaticParams, STATIC_PLACEHOLDER } from "@/lib/desktop-build";

/** Desktop export: /p/<id>/write/<n> is generated once under placeholders. */
export function generateStaticParams() {
  return desktopStaticParams([{ id: STATIC_PLACEHOLDER, n: STATIC_PLACEHOLDER }]);
}

export default function WriteRoute({ params }: { params: Promise<{ id: string; n: string }> }) {
  return <WritePage params={params} />;
}
