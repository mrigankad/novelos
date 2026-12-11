"use client";

import { useSyncExternalStore, type ReactNode } from "react";
import { IS_DESKTOP } from "@/lib/desktop-build";

const subscribe = () => () => {};

/**
 * Desktop build only: the static export has no real ids or pathname at build time, so the
 * app renders after mount, when the URL is known. Web and Docker render straight away.
 */
export function DesktopMountGate({ children }: { children: ReactNode }) {
  const mounted = useSyncExternalStore(subscribe, () => true, () => false);
  if (IS_DESKTOP && !mounted) return null;
  return <>{children}</>;
}
