import type { NextConfig } from "next";

const API = process.env.NOVEL_OS_API_URL ?? "http://127.0.0.1:8000";
// Desktop build (`npm run build:desktop`): a static export served by the Python engine,
// which is same-origin with /api, so there are no rewrites and no image optimiser.
const DESKTOP = process.env.NOVEL_OS_TARGET === "desktop";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Separate output dirs so `next build` never clobbers a running `next dev`.
  // The desktop export is written to distDir (Next uses it as the export folder when output is
  // "export"), so it becomes web/out, the folder the engine serves with --ui-dir.
  distDir: DESKTOP ? "out" : process.env.NODE_ENV === "production" ? ".next-prod" : ".next",
  // The dev server trusts only `localhost` by default; the studio is also opened by address.
  allowedDevOrigins: ["127.0.0.1"],
  // Keep `next dev` from writing its own AGENTS.md into the project.
  agentRules: false, // and experimental.agentUpgrade below
  poweredByHeader: false,
  // Off on purpose: Next would gzip the proxied SSE stream (/api/.../events) and buffer it.
  // FastAPI already gzips API responses; put a CDN or reverse proxy in front for static assets.
  compress: false,
  experimental: { optimizePackageImports: ["lucide-react"], agentUpgrade: false },
  // Read by client code (lib/route-params.ts) so the desktop build can pick ids from the URL.
  env: { NOVEL_OS_DESKTOP: DESKTOP ? "1" : "0" },
  ...(DESKTOP
    ? {
        output: "export" as const,
        images: { unoptimized: true },
      }
    : {
        // Self-contained server bundle (.next-prod/standalone/server.js) for the Docker image.
        // Rewrites still work; their destination is fixed at build time from NOVEL_OS_API_URL.
        output: "standalone" as const,
        // Trace from web/ itself, so a lockfile in a parent folder can't nest server.js deep inside.
        outputFileTracingRoot: process.cwd(),
        // The FastAPI server owns /api; the browser stays same-origin (no CORS, one port).
        async rewrites() {
          return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
        },
      }),
};

export default nextConfig;
