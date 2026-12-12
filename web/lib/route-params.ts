/**
 * Dynamic route params that work in both builds.
 *
 * Web and Docker (`output: "standalone"`): Next resolves params from the real URL.
 *
 * Desktop (`output: "export"`): each dynamic route is exported once under a placeholder
 * id ("_"), and the engine serves that HTML for any real id. The real id is then read from
 * the browser URL. Desktop pages render nothing until mounted (see DesktopMountGate), so the
 * placeholder never reaches the DOM and hydration matches the prerendered shell.
 */
import { use } from "react";
import { usePathname } from "next/navigation";
import { IS_DESKTOP } from "@/lib/desktop-build";

/**
 * Match a Next-style pattern such as "/p/[id]/write/[n]" against a pathname.
 * The pattern may be the start of a longer path: the pages under /p/<id>/ and their layout all
 * ask for "/p/[id]". Returns the decoded params, or null when the pathname does not fit.
 */
export function matchRoute(pattern: string, pathname: string): Record<string, string> | null {
  const want = pattern.split("/").filter(Boolean);
  const got = pathname.split("/").filter(Boolean);
  if (got.length < want.length) return null;
  const out: Record<string, string> = {};
  for (let i = 0; i < want.length; i++) {
    const seg = want[i];
    const dynamic = /^\[(\w+)\]$/.exec(seg);
    if (dynamic) {
      let value: string;
      try {
        value = decodeURIComponent(got[i]);
      } catch {
        return null;
      }
      if (!value) return null;
      out[dynamic[1]] = value;
    } else if (seg !== got[i]) {
      return null;
    }
  }
  return out;
}

/**
 * The route params for a page or layout. `params` is what Next passed in (a promise in
 * Next 16). In the desktop build, the values are read from the URL instead.
 */
export function useRouteParams<K extends string>(
  pattern: string,
  params: Promise<Record<K, string>> | Record<K, string>,
): Record<K, string> {
  const fromNext = params instanceof Promise ? use(params) : params;
  const pathname = usePathname() ?? "";
  const fromUrl = IS_DESKTOP ? matchRoute(pattern, pathname) : null;
  return (fromUrl as Record<K, string> | null) ?? fromNext;
}
