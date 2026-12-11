import { expect, type APIRequestContext } from "@playwright/test";
import { inflateRawSync } from "node:zlib";

/** API calls go through the web origin, so they exercise the same rewrite the studio uses. */
export interface ChapterInfo { number: number; title: string; text: string; word_count: number; synopsis: string }
export interface StageInfo { task: string; status: string; error?: string | null }

export async function createBook(request: APIRequestContext, title: string): Promise<string> {
  const res = await request.post("/api/projects", { data: { title, genre: "Literary", target_words: 3000 } });
  expect(res.ok(), await res.text()).toBeTruthy();
  return (await res.json()).id as string;
}

export async function getChapter(request: APIRequestContext, projectId: string, n: number): Promise<ChapterInfo> {
  const res = await request.get(`/api/projects/${projectId}/chapters/${n}`);
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.json();
}

export async function stages(request: APIRequestContext, projectId: string, n: number): Promise<StageInfo[]> {
  const res = await request.get(`/api/projects/${projectId}/chapters/${n}/agent-status`);
  expect(res.ok(), await res.text()).toBeTruthy();
  return (await res.json()).stages as StageInfo[];
}

/** Waits until the named stage has finished, failing with its error if it failed. */
export async function expectStageDone(request: APIRequestContext, projectId: string, n: number, task: string) {
  await expect.poll(async () => {
    const st = (await stages(request, projectId, n)).find((s) => s.task === task);
    if (st?.status === "failed") throw new Error(`${task} failed: ${st.error ?? "no error text"}`);
    return st?.status ?? "missing";
  }, { message: `${task} did not finish`, timeout: 120_000, intervals: [500] }).toBe("done");
}

/**
 * Reads the first local file header of a zip and returns that entry's text. EPUB requires
 * "mimetype" to be the first entry and stored uncompressed, so this is the cheap check.
 */
export function firstZipEntry(buf: Buffer): { name: string; data: string } {
  expect(buf.readUInt32LE(0), "zip local file header").toBe(0x04034b50);
  const eocd = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  expect(eocd, "zip end-of-central-directory record").toBeGreaterThan(0);
  const method = buf.readUInt16LE(8);
  const compressed = buf.readUInt32LE(18);
  const nameLen = buf.readUInt16LE(26);
  const extraLen = buf.readUInt16LE(28);
  const name = buf.subarray(30, 30 + nameLen).toString("utf8");
  const start = 30 + nameLen + extraLen;
  const raw = buf.subarray(start, start + compressed);
  const data = method === 0 ? raw : method === 8 ? inflateRawSync(raw) : Buffer.alloc(0);
  return { name, data: data.toString("utf8") };
}
