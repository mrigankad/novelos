import { expect, test } from "@playwright/test";
import { getChapter } from "./helpers";

test("rename a character in the Codex, replace the name in the manuscript, then undo", async ({ page, request }) => {
  const project = await (await request.post("/api/projects/sample")).json();
  const before = (await getChapter(request, project.id, 1)).text;
  const entries = await (await request.get(`/api/projects/${project.id}/codex?q=Tomas Reed`)).json();

  await page.goto(`/p/${project.id}/codex?entry=${entries[0].id}`);
  await page.getByLabel("Name", { exact: true }).fill("Tomas Hale");
  await page.getByRole("button", { name: "Save changes" }).click();
  await page.getByRole("link", { name: "Replace it with Tomas Hale" }).click();

  await expect(page.getByLabel("Find", { exact: true })).toHaveValue("Tomas Reed");
  await expect(page.getByLabel("Replace with")).toHaveValue("Tomas Hale");
  await page.getByRole("button", { name: /^Replace \d+ match/ }).click();
  await expect(page.getByText(/^Replaced \d+ match/)).toBeVisible();
  const after = (await getChapter(request, project.id, 1)).text;
  expect(after).toContain("Tomas Hale");
  expect(after).not.toContain("Tomas Reed");

  await page.getByRole("button", { name: "Undo all" }).click();
  await expect.poll(async () => (await getChapter(request, project.id, 1)).text).toBe(before);
});
