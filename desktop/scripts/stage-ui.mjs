// Stages the static engine UI into desktop/ui-staging, which tauri.conf.json
// bundles as resources under ui/. Source precedence:
//   1. NOVELOS_UI_DIR (absolute or relative to the repo root), e.g. web/out after `npm run build:desktop`
//   2. a placeholder page (for dev and the fake engine)
import { cp, mkdir, rm, writeFile, access } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const desktop = path.resolve(here, "..");
const repo = path.resolve(desktop, "..");
const out = path.join(desktop, "ui-staging");

const src = process.env.NOVELOS_UI_DIR
  ? path.resolve(repo, process.env.NOVELOS_UI_DIR)
  : null;

await rm(out, { recursive: true, force: true });
await mkdir(out, { recursive: true });

if (src) {
  try {
    await access(path.join(src, "index.html"));
  } catch {
    console.error(`stage-ui: NOVELOS_UI_DIR=${src} has no index.html`);
    process.exit(1);
  }
  await cp(src, out, { recursive: true });
  console.log(`stage-ui: copied ${src} -> ${out}`);
} else {
  await writeFile(
    path.join(out, "index.html"),
    "<!doctype html><meta charset=utf-8><title>Novel OS</title><p>Placeholder UI. Set NOVELOS_UI_DIR to build the real one.</p>\n",
  );
  console.log("stage-ui: wrote placeholder UI (NOVELOS_UI_DIR not set)");
}
