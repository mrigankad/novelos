import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { getChapter } from "./helpers";

const FIXTURE = fileURLToPath(new URL("./fixtures/small-manuscript.md", import.meta.url));

test("first run: a Markdown manuscript imports into a book with its chapters", async ({ page, request }) => {
  await page.goto("/");

  // The empty library shows the first-run panel. Any earlier spec would have filled it.
  const start = page.getByRole("region", { name: "Start your book" });
  await expect(start, "the library must be empty for the first-run import").toBeVisible();
  await start.locator('input[type="file"]').setInputFiles(FIXTURE);

  const check = page.getByRole("region", { name: "Check the split" });
  await expect(check).toBeVisible();
  await expect(check).toContainText("2 chapters");
  await check.getByRole("button", { name: /^Import 2 chapters$/ }).click();

  // One tracked job writes the chapters, runs Codex extraction and records facts, then opens the book.
  await page.waitForURL(/\/p\/[^/?#]+$/, { timeout: 120_000 });
  const projectId = new URL(page.url()).pathname.split("/")[2];

  await expect(page.locator('a[href*="/write/"]')).toHaveCount(2);
  const one = await getChapter(request, projectId, 1);
  const two = await getChapter(request, projectId, 2);
  expect(one.text).toContain("Mara reached the harbour");
  expect(two.text).toContain("The handwriting was her father");
  expect(one.word_count).toBeGreaterThan(20);
});
