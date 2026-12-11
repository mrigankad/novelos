// Records the README GIFs from the real studio: uvicorn + next dev on spare ports, a temporary
// data directory, and a local OpenAI-compatible endpoint (scripts/docs/mock_llm.py) that gives
// the agents their replies. Docs-only: not part of `npm run e2e`, which only runs web/e2e specs.
//
//   cd web && node ../scripts/docs/record_gifs.mjs            # all flows
//   cd web && node ../scripts/docs/record_gifs.mjs --only room,voice
//
// Needs Python with fastapi/uvicorn (E2E_PYTHON), ffmpeg on PATH or FFMPEG=<path>, and the
// Playwright browser (npx playwright install chromium). Output: docs/assets/gifs/*.gif.

import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "..", "..");
const WEB = path.join(REPO, "web");
const OUT = path.join(REPO, "docs", "assets", "gifs");
const PY = process.env.E2E_PYTHON ?? "python";
const FFMPEG = process.env.FFMPEG ?? "ffmpeg";
const API_PORT = Number(process.env.RECORD_API_PORT ?? 8775);
const WEB_PORT = Number(process.env.RECORD_WEB_PORT ?? 3125);
const MOCK_PORT = Number(process.env.RECORD_MOCK_PORT ?? 8791);
const FPS = 12;
const MAX_BYTES = 4 * 1024 * 1024;

const requireFromWeb = createRequire(path.join(WEB, "package.json"));
const { chromium, expect } = requireFromWeb("@playwright/test");

const only = process.argv.includes("--only")
  ? process.argv[process.argv.indexOf("--only") + 1].split(",")
  : null;

const BOOK_TITLE = "Low Tide at Varra";
const HIDE_DEV_UI = [
  "nextjs-portal", "[data-nextjs-dev-tools-button]", "[data-nextjs-toast]", "[data-next-badge-root]",
  "[data-nextjs-dialog-overlay]", "#__next-build-watcher", "#nextjs-dev-tools-button",
].join(", ") + " { display: none !important; }";

// ---------------------------------------------------------------- sample book content

const CHAPTER_2 = {
  title: "The Letter",
  text: [
    "Mara opened the letter at the top of the steps, where the wind could not take it. The handwriting was her father's, square and slanted the way it had been since he taught her to write her name on the back of a fish crate.",
    "The letter was dated the week Anton Ilse died. It said only that the Wren was ready, that the tide would serve on Tuesday, and that she should not trust anyone who offered to carry her bag.",
    "She read it twice. Then she read the postscript, which was written in a different ink and smudged as though the pen had been pressed too hard.",
    "Keep the brass key. The cabin is yours.",
    "Down on the quay a gull worked at something in the gutter. Mara folded the paper along its crease and put it back inside her coat, against the place where the key had been.",
  ].join("\n\n"),
};

const CHAPTER_3 = {
  title: "The Ledger",
  text: [
    "The harbour office had not been locked in a week. Mara turned the brass key in the lock and felt it catch on the old tumbler, the same small resistance her father had always cursed.",
    "Inside, the harbour ledger lay open on the desk at Tuesday. Anton Ilse had written the entry himself, in the capitals he kept for anything he meant to remember. Wren, out 04:10, back 16:40, one crew. Beside it someone had pencilled a second line in a hand she did not know.",
    "Corin Sayle came in without knocking. He looked at the key in her fingers and then at the page, and he said that Anton had walked into this office on Thursday and asked for the same entry.",
    "Your father is alive, Mara, he said, and he is not on the boat.",
  ].join("\n\n"),
};

const CODEX = [
  { name: "Anton Ilse", kind: "character", summary: "Mara's father, a boat owner in Varra. Went out in the Wren." },
  { name: "Corin Sayle", kind: "character", summary: "Harbourmaster of Varra. Has known the Ilse family for forty years." },
  { name: "Varra", kind: "location", summary: "A fishing town on a tidal estuary. The harbour wall is older than the church." },
  { name: "The Wren", kind: "item", summary: "A fourteen-foot wooden boat, painted green, kept on the inside berth." },
];

const VOICE_SAMPLES = [
  "The town woke the way it always had, in pieces. First the gulls, then the ice being broken off the pump, then the first cart on the cobbles. Nobody hurried. Nobody needed to. The tide kept its own hours and the people kept theirs, and between the two there was a kind of agreement that no one had ever written down.",
  "She had not expected the house to be so small. Her father had filled it anyway, with nets and coats and the smell of tar, and without him it looked like a place waiting for someone to come back and apologise for the mess. Mara stood in the doorway with her bag still on her shoulder and did not go in.",
];

// ---------------------------------------------------------------- process helpers

const children = [];

function start(cmd, args, opts) {
  const child = spawn(cmd, args, { stdio: ["ignore", "pipe", "pipe"], ...opts });
  child.stderr.on("data", () => {});
  child.stdout.on("data", () => {});
  children.push(child);
  return child;
}

async function waitFor(url, label, ms = 150_000) {
  const until = Date.now() + ms;
  for (;;) {
    try {
      const res = await fetch(url);
      if (res.status < 500) return;
    } catch {
      /* not up yet */
    }
    if (Date.now() > until) throw new Error(`${label} did not start at ${url}`);
    await new Promise((r) => setTimeout(r, 500));
  }
}

function stopAll() {
  for (const child of children) {
    if (child.exitCode !== null) continue;
    if (process.platform === "win32") {
      spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      child.kill("SIGTERM");
    }
  }
}

function startServers(dataDir) {
  const mockEnv = { ...process.env };
  start(PY, [path.join(HERE, "mock_llm.py"), "--port", String(MOCK_PORT)], { cwd: REPO, env: mockEnv });
  const apiEnv = {
    ...process.env,
    NOVEL_OS_DATA_DIR: dataDir,
    NOVEL_OS_NO_EMBED: "1",
    NOVEL_OS_LOCAL_ONLY: "0",
    NOVEL_OS_PASSWORD: "",
    NOVEL_OS_DATABASE_URL: "",
    NOVEL_OS_LLM_PROVIDER: "openai",
    OPENAI_API_KEY: "docs-key",
    OPENAI_BASE_URL: `http://127.0.0.1:${MOCK_PORT}/v1`,
  };
  delete apiEnv.NOVEL_OS_LLM;
  start(PY, ["-m", "uvicorn", "server.main:app", "--host", "127.0.0.1", "--port", String(API_PORT)], { cwd: REPO, env: apiEnv });
  start("npx", ["next", "dev", "-p", String(WEB_PORT)], {
    cwd: WEB,
    env: { ...process.env, NOVEL_OS_API_URL: `http://127.0.0.1:${API_PORT}` },
    shell: true,
  });
}

// ---------------------------------------------------------------- recording helpers

async function open(page, url) {
  await page.goto(url);
  await page.addStyleTag({ content: HIDE_DEV_UI });
}

// Next dev compiles a route on its first request. Hit the routes once, unrecorded, so the
// video starts on a painted page rather than a blank compile.
async function warm(request, urls) {
  for (const url of urls) await request.get(url).catch(() => {});
}

const pause = (page, ms) => page.waitForTimeout(ms);

// Marks the moment the content is on screen. recordFlow trims the video up to here, so a GIF
// never opens on a loading skeleton.
const ready = (page) => { page.__readyAt = Date.now(); };

async function waitStage(request, projectId, n, task) {
  await expect.poll(async () => {
    const res = await request.get(`/api/projects/${projectId}/chapters/${n}/agent-status`);
    const st = ((await res.json()).stages ?? []).find((s) => s.task === task);
    if (st?.status === "failed") throw new Error(`${task} failed: ${st.error ?? ""}`);
    return st?.status ?? "missing";
  }, { timeout: 150_000, intervals: [400] }).toBe("done");
}

async function seed(request, projectId) {
  for (const entry of CODEX) {
    const res = await request.post(`/api/projects/${projectId}/codex`, { data: entry });
    expect(res.ok(), await res.text()).toBeTruthy();
  }
  // Chapter 1 stays empty: the drafting flow writes it live.
  const first = await request.post(`/api/projects/${projectId}/chapters`, { data: { title: "The Boat", text: "" } });
  expect(first.ok(), await first.text()).toBeTruthy();
  for (const ch of [CHAPTER_2, CHAPTER_3]) {
    const res = await request.post(`/api/projects/${projectId}/chapters`, { data: ch });
    expect(res.ok(), await res.text()).toBeTruthy();
  }
  for (const text of VOICE_SAMPLES) {
    const res = await request.post(`/api/projects/${projectId}/voice/samples`, { data: { title: "Sample", text } });
    expect(res.ok(), await res.text()).toBeTruthy();
  }
  await request.post(`/api/projects/${projectId}/voice/learn`);
}

// ---------------------------------------------------------------- flows

const flows = {
  // (a) library, then a new book
  async library({ page, record }) {
    await open(page, "/");
    await pause(page, 1600);
    await page.getByRole("button", { name: "New book" }).click();
    await pause(page, 700);
    await page.getByLabel("Working title").fill(BOOK_TITLE);
    await pause(page, 400);
    await page.getByLabel("Genre").fill("Literary");
    await pause(page, 500);
    await page.getByRole("button", { name: "Create book" }).click();
    await page.waitForURL(/\/p\/[^/?#]+$/, { timeout: 60_000 });
    await pause(page, 2200);
    record.projectId = new URL(page.url()).pathname.split("/")[2];
  },

  // (b) plan a chapter, then the beat-by-beat draft streams in
  async draft({ page, request, projectId }) {
    await warm(request, [`/p/${projectId}/write/1`]);
    await open(page, `/p/${projectId}/write/1`);
    await pause(page, 1200);
    // Fold the binder and the sidebar so the beat list has the width it needs.
    await page.getByRole("button", { name: "Hide chapters" }).click();
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await pause(page, 900);
    await page.getByRole("button", { name: "Chapter agents" }).click();
    const agents = page.getByRole("dialog", { name: "Chapter agents" });
    await agents.getByRole("button", { name: "Plan", exact: true }).click();
    await waitStage(request, projectId, 1, "plan");
    await pause(page, 1600);
    await agents.getByRole("button", { name: "Draft", exact: true }).click();
    await pause(page, 900);
    await agents.getByRole("button", { name: "Draft", exact: true }).click();
    await waitStage(request, projectId, 1, "draft");
    await pause(page, 1000);
    await page.keyboard.press("Escape");
    // The editor loads the chapter when it mounts; reopen the chapter to show the saved draft.
    await page.reload();
    await page.locator(".ProseMirror").getByText("Mara reached the harbour", { exact: false }).first().waitFor({ timeout: 30_000 });
    await pause(page, 3200);
  },

  // (c) continuity findings, each with the sentences it rests on
  async continuity({ page, request, projectId }) {
    await warm(request, [`/p/${projectId}/continuity`]);
    await open(page, `/p/${projectId}/continuity`);
    await page.getByText("Anton Ilse is dead").first().waitFor({ timeout: 60_000 });
    ready(page);
    await pause(page, 3200);
  },

  // (d) writers' room: an @mention, then a handoff the author approves
  async room({ page, request, projectId }) {
    await warm(request, [`/p/${projectId}/room?chapter=2`]);
    await open(page, `/p/${projectId}/room?chapter=2`);
    await pause(page, 1200);
    const composer = page.getByPlaceholder(/message the room/i);
    await composer.click();
    await pause(page, 300);
    await composer.pressSequentially("@Scribe the letter beat should open on the handwriting. ", { delay: 25 });
    await pause(page, 500);
    await page.keyboard.press("Enter");
    const approve = page.getByRole("button", { name: "Approve", exact: true }).first();
    await approve.waitFor({ timeout: 90_000 });
    await pause(page, 1800);
    await approve.click();
    await pause(page, 4000);
  },

  // (e) Voice Lab score
  async voice({ page, request, projectId }) {
    await warm(request, [`/p/${projectId}/voice`]);
    await open(page, `/p/${projectId}/voice`);
    await page.getByText("Measured traits").first().waitFor({ timeout: 60_000 });
    ready(page);
    await pause(page, 3000);
  },

  // (f) beta reader on a phone
  async beta({ page, request, projectId }) {
    await warm(request, ["/read/x"]);
    const round = await request.post(`/api/projects/${projectId}/beta/rounds`, { data: { name: "First read", chapters: [2, 3] } });
    const roundId = (await round.json()).id;
    const reader = await request.post(`/api/projects/${projectId}/beta/rounds/${roundId}/readers`, { data: { name: "Ada" } });
    const token = (await reader.json()).token;
    await open(page, `/read/${token}`);
    await page.getByText("Mara opened the letter").first().waitFor({ timeout: 60_000 });
    ready(page);
    await pause(page, 1800);
    await page.touchscreen.tap(330, 420).catch(() => {});
    await pause(page, 2000);
  },
};

const FLOW_VIEW = {
  library: { width: 1280, height: 800, name: "library" },
  draft: { width: 1280, height: 800, name: "draft" },
  continuity: { width: 1280, height: 800, name: "continuity" },
  room: { width: 1280, height: 800, name: "room" },
  voice: { width: 1280, height: 800, name: "voice" },
  beta: { width: 390, height: 844, name: "beta", mobile: true },
};

// ---------------------------------------------------------------- video to GIF

function ffmpeg(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(FFMPEG, ["-hide_banner", "-loglevel", "error", "-y", ...args], { stdio: ["ignore", "ignore", "pipe"] });
    let err = "";
    child.stderr.on("data", (d) => (err += d));
    child.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg ${code}: ${err}`))));
  });
}

// Encodes at the widest of the candidate widths that keeps the file under the size cap.
async function toGif(webm, gif, widths, workDir, trim = 0) {
  const palette = path.join(workDir, `${path.basename(gif, ".gif")}-palette.png`);
  let bytes = 0;
  for (const width of widths) {
    const scale = `fps=${FPS},scale=${width}:-1:flags=lanczos`;
    const seek = trim > 0 ? ["-ss", trim.toFixed(2)] : [];
    await ffmpeg([...seek, "-i", webm, "-vf", `${scale},palettegen=max_colors=192:stats_mode=diff`, palette]);
    await ffmpeg([...seek, "-i", webm, "-i", palette, "-lavfi", `${scale}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle`, gif]);
    bytes = fs.statSync(gif).size;
    if (bytes <= MAX_BYTES) break;
  }
  return bytes;
}

// ---------------------------------------------------------------- main

async function main() {
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "novel-os-docs-"));
  const workDir = fs.mkdtempSync(path.join(os.tmpdir(), "novel-os-gifs-"));
  fs.mkdirSync(OUT, { recursive: true });
  const names = Object.keys(flows).filter((n) => !only || only.includes(n));
  const gifFile = {
    library: "01-create-a-book.gif",
    draft: "02-plan-and-draft.gif",
    continuity: "03-continuity-evidence.gif",
    room: "04-writers-room-handoff.gif",
    voice: "05-voice-lab.gif",
    beta: "06-beta-reader-phone.gif",
  };

  startServers(dataDir);
  await waitFor(`http://127.0.0.1:${MOCK_PORT}/v1/models`, "mock model");
  await waitFor(`http://127.0.0.1:${API_PORT}/api/health`, "API");
  await waitFor(`http://127.0.0.1:${WEB_PORT}/`, "web");

  const browser = await chromium.launch();
  const baseURL = `http://127.0.0.1:${WEB_PORT}`;
  const api = await requireFromWeb("@playwright/test").request.newContext({ baseURL });
  const report = [];
  let projectId = null;
  try {
    // Library first, so the empty-state panel and the create form are on screen. It creates the book.
    if (names.includes("library")) {
      await recordFlow(browser, FLOW_VIEW.library, "library", { request: api, record: {} }, gifFile, workDir, report, (r) => {
        projectId = r.projectId;
      });
      await seed(api, projectId);
    } else {
      const res = await api.get("/api/projects");
      projectId = (await res.json()).find((p) => p.title === BOOK_TITLE)?.id;
    }
    if (!projectId) throw new Error(`no "${BOOK_TITLE}" book; run the library flow first`);

    for (const name of names.filter((n) => n !== "library")) {
      await recordFlow(browser, FLOW_VIEW[name], name, { request: api, projectId }, gifFile, workDir, report);
    }
  } finally {
    await api.dispose();
    await browser.close();
    stopAll();
  }
  for (const line of report) console.log(line);
}

async function recordFlow(browser, view, name, ctx, gifFile, workDir, report, onDone) {
  const videoDir = fs.mkdtempSync(path.join(workDir, `${name}-`));
  const context = await browser.newContext({
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    viewport: { width: view.width, height: view.height },
    deviceScaleFactor: 1,
    isMobile: !!view.mobile,
    hasTouch: !!view.mobile,
    recordVideo: { dir: videoDir, size: { width: view.width, height: view.height } },
  });
  // Next's dev error badge is injected as a <nextjs-portal> element. Remove it from the DOM so
  // no frame shows the dev overlay. The studio itself is untouched.
  await context.addInitScript(() => {
    setInterval(() => document.querySelectorAll("nextjs-portal").forEach((el) => el.remove()), 150);
  });
  const page = await context.newPage();
  // Errors shown in the dev overlay would end up on screen, so surface them while recording.
  page.on("console", (m) => { if (m.type() === "error") console.log(`[${name}] console: ${m.text().slice(0, 200)}`); });
  page.on("pageerror", (e) => console.log(`[${name}] pageerror: ${e.message.slice(0, 200)}`));
  const t0 = Date.now();
  const runner = { ...ctx, page, record: ctx.record ?? {} };
  try {
    await flows[name](runner);
  } finally {
    await context.close();
  }
  const trim = Math.max(0, ((page.__readyAt ?? t0) - t0) / 1000 - 0.4);
  if (onDone) onDone(runner.record);
  const video = await page.video()?.path();
  if (!video) throw new Error(`no video for ${name}`);
  const gif = path.join(OUT, gifFile[name]);
  const widths = view.mobile ? [390] : [960, 880, 800, 720];
  const bytes = await toGif(video, gif, widths, workDir, trim);
  report.push(`${gifFile[name]}  ${(bytes / 1024 / 1024).toFixed(2)} MB${bytes > MAX_BYTES ? "  OVER 4 MB" : ""}`);
}

main().catch((err) => {
  stopAll();
  console.error(err);
  process.exit(1);
});
