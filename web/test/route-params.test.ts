import { matchRoute } from "@/lib/route-params";
import { desktopStaticParams, STATIC_PLACEHOLDER } from "@/lib/desktop-build";

test("matches a project page and its nested write route", () => {
  expect(matchRoute("/p/[id]", "/p/abc-123")).toEqual({ id: "abc-123" });
  expect(matchRoute("/p/[id]/write/[n]", "/p/abc/write/12")).toEqual({ id: "abc", n: "12" });
});

test("ignores trailing slashes and rejects other routes", () => {
  expect(matchRoute("/p/[id]", "/p/abc/")).toEqual({ id: "abc" });
  expect(matchRoute("/p/[id]/write/[n]", "/p/abc/write")).toBeNull();
  expect(matchRoute("/read/[token]", "/settings/x")).toBeNull();
});

test("a page below the book still gets the book's id", () => {
  for (const page of ["voice", "codex", "find", "write/12"]) {
    expect(matchRoute("/p/[id]", `/p/abc/${page}`)).toEqual({ id: "abc" });
  }
});

test("decodes percent-encoded params and refuses an empty one", () => {
  expect(matchRoute("/read/[token]", "/read/a%20b")).toEqual({ token: "a b" });
  expect(matchRoute("/read/[token]", "/read/%E0%A4%A")).toBeNull();
});

test("static placeholder is used by the desktop export only", () => {
  expect(STATIC_PLACEHOLDER).toBe("_");
  // Vitest runs without NOVEL_OS_DESKTOP=1, which is the web and Docker build.
  expect(desktopStaticParams([{ id: STATIC_PLACEHOLDER }])).toEqual([]);
});
