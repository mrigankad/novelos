/**
 * Desktop build flags. Server-safe (no hooks), so server pages can import them for
 * generateStaticParams. The desktop build sets NOVEL_OS_DESKTOP through next.config.ts.
 */
export const IS_DESKTOP = process.env.NOVEL_OS_DESKTOP === "1";

/** The id/token written into the static export; the real value comes from the URL. */
export const STATIC_PLACEHOLDER = "_";

/** generateStaticParams for the desktop export; nothing extra for web and Docker. */
export function desktopStaticParams<T extends Record<string, string>>(params: T[]): T[] {
  return IS_DESKTOP ? params : [];
}
