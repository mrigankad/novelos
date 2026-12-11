import { configDefaults, defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./", import.meta.url)) } },
  // e2e/ holds Playwright specs, which run under `npm run e2e`, not under Vitest.
  test: { environment: "jsdom", globals: true, setupFiles: "./test/setup.ts", exclude: [...configDefaults.exclude, "e2e/**"] },
});
