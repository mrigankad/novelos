import { defineConfig, devices } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

// Spare ports, so a studio already running on 8000/3000 is left alone.
const API_PORT = Number(process.env.E2E_API_PORT ?? 8765);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3100);
const E2E_DIR = fileURLToPath(new URL(".", import.meta.url));
const WEB_DIR = path.resolve(E2E_DIR, "..");
const REPO_DIR = path.resolve(WEB_DIR, "..");
// One fresh database per run. Set before the workers start, so they inherit the same path.
process.env.E2E_DATA_DIR ??= fs.mkdtempSync(path.join(os.tmpdir(), "novel-os-e2e-"));
const PYTHON = process.env.E2E_PYTHON ?? "python";

// The fake provider answers every model call deterministically, so no key or network is needed.
const apiEnv = {
  ...process.env,
  NOVEL_OS_LLM: "fake",
  NOVEL_OS_DATA_DIR: process.env.E2E_DATA_DIR,
  NOVEL_OS_NO_EMBED: "1",
  NOVEL_OS_LOCAL_ONLY: "0",
  NOVEL_OS_PASSWORD: "",
  NOVEL_OS_DATABASE_URL: "",
} as Record<string, string>;

export default defineConfig({
  testDir: E2E_DIR,
  testMatch: /.*\.spec\.ts$/,
  // One server and one database: the specs run in file-name order and build on each other.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  reporter: [["list"]],
  outputDir: path.join(WEB_DIR, "test-results", "e2e"),
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `"${PYTHON}" -m uvicorn server.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: REPO_DIR,
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      env: apiEnv,
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: "ignore",
      stderr: "pipe",
    },
    {
      command: `npx next dev -p ${WEB_PORT}`,
      cwd: WEB_DIR,
      url: `http://127.0.0.1:${WEB_PORT}`,
      env: { ...process.env, NOVEL_OS_API_URL: `http://127.0.0.1:${API_PORT}` } as Record<string, string>,
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: "ignore",
      stderr: "pipe",
    },
  ],
});
