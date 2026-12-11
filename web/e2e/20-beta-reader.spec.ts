import { expect, test } from "@playwright/test";

// A phone-sized beta reader: no sideways scrolling, and a tap on the right third pages forward.
test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

const PARAGRAPH = "The tide came in over the causeway while the lamps were being lit, and nobody thought to warn the ferry. ";

test("beta reader at 390 x 844 fits the screen and pages on a right-third tap", async ({ page, request }) => {
  const created = await request.post("/api/projects", { data: { title: "Lantern Hill", genre: "Literary", target_words: 3000 } });
  const projectId = (await created.json()).id as string;
  const body = Array.from({ length: 40 }, (_, i) => `Paragraph ${i + 1}. ${PARAGRAPH.repeat(2)}`).join("\n\n");
  for (const n of [1, 2]) {
    const ch = await request.post(`/api/projects/${projectId}/chapters`, { data: { title: `Chapter ${n}`, text: body } });
    expect(ch.ok()).toBeTruthy();
  }
  const round = await request.post(`/api/projects/${projectId}/beta/rounds`, { data: { name: "First read", chapters: [1, 2] } });
  const roundId = (await round.json()).id as string;
  const reader = await request.post(`/api/projects/${projectId}/beta/rounds/${roundId}/readers`, { data: { name: "Ada" } });
  const token = (await reader.json()).token as string;

  await page.goto(`/read/${token}`);
  await expect(page.getByRole("progressbar", { name: "Chapter progress" })).toBeVisible();
  await expect(page.getByText("Paragraph 1.").first()).toBeVisible();

  // The studio scrolls inside <main id="main">; check both the document and that box for sideways overflow.
  const overflow = await page.evaluate(() => {
    const main = document.getElementById("main")!;
    return {
      doc: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      main: main.scrollWidth - main.clientWidth,
    };
  });
  expect(overflow.doc, "document is wider than the phone").toBeLessThanOrEqual(0);
  expect(overflow.main, "content is wider than the phone").toBeLessThanOrEqual(0);

  const scrollTop = () => page.evaluate(() => document.getElementById("main")!.scrollTop);
  const before = await scrollTop();
  // x = 350 of 390 is in the right third; y = 500 is over the text, not a control.
  await page.touchscreen.tap(350, 500);
  await expect.poll(scrollTop).toBeGreaterThan(before + 100);
  // Still on chapter 1: a page turn inside the chapter is not a chapter change.
  await expect(page.getByRole("heading", { name: "Chapter 1" })).toBeVisible();
});
