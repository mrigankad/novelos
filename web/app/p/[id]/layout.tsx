import type { ReactNode } from "react";
import { ProjectShell } from "@/components/project/project-shell";
import { desktopStaticParams, STATIC_PLACEHOLDER } from "@/lib/desktop-build";

/** Desktop export: every /p/<id>/... page is generated once under the placeholder id. */
export function generateStaticParams() {
  return desktopStaticParams([{ id: STATIC_PLACEHOLDER }]);
}

export default function ProjectLayout({ children, params }: { children: ReactNode; params: Promise<{ id: string }> }) {
  return <ProjectShell params={params}>{children}</ProjectShell>;
}
