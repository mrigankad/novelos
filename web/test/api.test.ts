import { api, ApiError } from "@/lib/api";

function stubFetch(res: Response) {
  const fn = vi.fn(async () => res);
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => { vi.unstubAllGlobals(); });

test("prefixes the path with /api and sends JSON bodies", async () => {
  const fetchMock = stubFetch(new Response(JSON.stringify({ ok: 1 }), { headers: { "content-type": "application/json" } }));
  const out = await api.post<{ ok: number }>("/projects", { title: "T" });
  expect(out).toEqual({ ok: 1 });
  const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("/api/projects");
  expect(init.method).toBe("POST");
  expect(init.body).toBe('{"title":"T"}');
  expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
});

test("a FastAPI string detail becomes the ApiError message, with the status", async () => {
  stubFetch(new Response(JSON.stringify({ detail: "Chapter not found" }), {
    status: 404, headers: { "content-type": "application/json" },
  }));
  const err = await api.get("/p/1/chapters/9").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).status).toBe(404);
  expect((err as ApiError).message).toBe("Chapter not found");
});

test("a validation detail (array) is serialised so the user sees the reason", async () => {
  const detail = [{ loc: ["body", "title"], msg: "field required" }];
  stubFetch(new Response(JSON.stringify({ detail }), { status: 422, headers: { "content-type": "application/json" } }));
  const err = await api.post("/projects", {}).catch((e: unknown) => e);
  expect((err as ApiError).status).toBe(422);
  expect((err as ApiError).message).toBe(JSON.stringify(detail));
});

test("a JSON error without detail falls back to the whole body", async () => {
  stubFetch(new Response(JSON.stringify({ error: "nope" }), { status: 400, headers: { "content-type": "application/json" } }));
  const err = await api.get("/x").catch((e: unknown) => e);
  expect((err as ApiError).message).toBe('{"error":"nope"}');
});

test("a non-JSON error uses the status text", async () => {
  stubFetch(new Response("<html>bad gateway</html>", { status: 502, statusText: "Bad Gateway" }));
  const err = await api.get("/x").catch((e: unknown) => e);
  expect((err as ApiError).status).toBe(502);
  expect((err as ApiError).message).toBe("Bad Gateway");
});

test("an error with no status text falls back to the HTTP code", async () => {
  stubFetch(new Response("", { status: 500, statusText: "" }));
  const err = await api.get("/x").catch((e: unknown) => e);
  expect((err as ApiError).message).toBe("HTTP 500");
});

test("204 No Content resolves to undefined", async () => {
  stubFetch(new Response(null, { status: 204 }));
  await expect(api.del("/p/1/media/2")).resolves.toBeUndefined();
});

test("non-JSON success returns the text", async () => {
  stubFetch(new Response("# chapter", { headers: { "content-type": "text/markdown" } }));
  await expect(api.get<string>("/p/1/export.md")).resolves.toBe("# chapter");
});
