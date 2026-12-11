import { expect, test } from "@playwright/test";
import fs from "node:fs";
import { expectStageDone, firstZipEntry, getChapter } from "./helpers";

test("write, plan, draft, check, accept a revision and export EPUB", async ({ page, request }) => {
  // Create the book from the library.
  await page.goto("/");
  await page.getByRole("button", { name: "New book" }).click();
  await page.getByLabel("Working title").fill("The Glass Orchard");
  await page.getByRole("button", { name: "Create book" }).click();
  await page.waitForURL(/\/p\/[^/?#]+$/);
  const projectId = new URL(page.url()).pathname.split("/")[2];

  // Add chapter 1 from the book page.
  await page.getByPlaceholder("Add a chapter…").fill("Harbour at Dawn");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.locator(`a[href="/p/${projectId}/write/1"]`)).toBeVisible();

  // The writing screen. The agents panel beside the text runs each stage.
  await page.goto(`/p/${projectId}/write/1`);
  // On a laptop-width screen the agents panel opens as a drawer from the chapter bar.
  await page.getByRole("button", { name: "Chapter agents" }).click();
  const agents = page.getByRole("dialog", { name: "Chapter agents" });
  await agents.getByRole("button", { name: "Plan", exact: true }).click();
  await expectStageDone(request, projectId, 1, "plan");
  await expect.poll(async () => (await getChapter(request, projectId, 1)).synopsis).not.toBe("");

  await agents.getByRole("button", { name: "Draft", exact: true }).click();
  await expectStageDone(request, projectId, 1, "draft");
  const drafted = await getChapter(request, projectId, 1);
  expect(drafted.word_count).toBeGreaterThan(500);
  expect(drafted.text).toContain("very ");

  // Continuity: the Guardian's check runs against the Codex and memory.
  await agents.getByRole("button", { name: "Check", exact: true }).click();
  await expectStageDone(request, projectId, 1, "check");

  // Editor proposal: it arrives in the writers' room with Accept and Reject.
  await agents.getByRole("button", { name: "Edit", exact: true }).click();
  await expectStageDone(request, projectId, 1, "edit");
  await page.goto(`/p/${projectId}/room?chapter=1`);
  const accept = page.getByRole("button", { name: "Accept", exact: true });
  await expect(accept).toBeVisible({ timeout: 30_000 });
  await accept.click();
  await expect.poll(async () => (await getChapter(request, projectId, 1)).text).not.toContain("very ");
  await expect(page.getByText("Accepted. The chapter text now uses this revision.").first()).toBeVisible();

  // Export: the EPUB is a zip whose first entry is an uncompressed mimetype.
  await page.goto(`/p/${projectId}/publish`);
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "EPUB", exact: true }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.epub$/i);
  const file = await download.path();
  const bytes = fs.readFileSync(file);
  expect(bytes.subarray(0, 2).toString("latin1")).toBe("PK");
  const first = firstZipEntry(bytes);
  expect(first.name).toBe("mimetype");
  expect(first.data).toBe("application/epub+zip");
});
