import { ApiError, formatDetail } from "@/lib/api";

test("string detail passes through", () => {
  expect(formatDetail("Chapter not found")).toBe("Chapter not found");
});

test("FastAPI validation list becomes readable sentences", () => {
  const detail = [
    { type: "string_too_short", loc: ["body", "title"], msg: "String should have at least 1 character" },
    { type: "int_parsing", loc: ["body", "target_words"], msg: "Input should be a valid integer" },
  ];
  expect(formatDetail(detail)).toBe(
    "title: String should have at least 1 character. target_words: Input should be a valid integer.",
  );
});

test("nested locations drop the body/query prefix and list indices", () => {
  expect(formatDetail([{ loc: ["body", "beats", 2], msg: "value is not a valid string" }]))
    .toBe("beats: Value is not a valid string.");
});

test("{ msg } objects and unknown shapes fall back safely", () => {
  expect(formatDetail({ msg: "Quota reached" })).toBe("Quota reached");
  expect(formatDetail({ something: 1 }, "Request failed")).toBe("Request failed");
  expect(formatDetail(undefined, "")).toBe("");
});

test("ApiError exposes notFound for 404 only", () => {
  expect(new ApiError(404, "x").notFound).toBe(true);
  expect(new ApiError(500, "x").notFound).toBe(false);
});
