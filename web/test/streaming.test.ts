import { act, renderHook } from "@testing-library/react";
import { streaming, useIsStreaming } from "@/lib/streaming";

afterEach(() => {
  // The registry is module-level; clear anything a test left running.
  for (const id of ["m1", "m2"]) streaming.end(id);
});

test("useIsStreaming follows start and end for one message", () => {
  const { result } = renderHook(() => useIsStreaming("m1"));
  expect(result.current).toBe(false);
  act(() => streaming.start("m1"));
  expect(result.current).toBe(true);
  act(() => streaming.end("m1"));
  expect(result.current).toBe(false);
});

test("messages are independent", () => {
  const one = renderHook(() => useIsStreaming("m1"));
  const two = renderHook(() => useIsStreaming("m2"));
  act(() => streaming.start("m2"));
  expect(one.result.current).toBe(false);
  expect(two.result.current).toBe(true);
});

test("start is idempotent and end on an idle message is a no-op", () => {
  const { result } = renderHook(() => useIsStreaming("m1"));
  act(() => { streaming.start("m1"); streaming.start("m1"); });
  expect(result.current).toBe(true);
  act(() => streaming.end("m1"));
  expect(result.current).toBe(false);
  act(() => streaming.end("m1"));
  expect(result.current).toBe(false);
});

test("a message that is already streaming reports true to a late subscriber", () => {
  act(() => streaming.start("m1"));
  const { result } = renderHook(() => useIsStreaming("m1"));
  expect(result.current).toBe(true);
  act(() => streaming.end("m1"));
});
