import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { QueryState } from "@/components/ui/query-state";
import { ApiError } from "@/lib/api";

type Q = Parameters<typeof QueryState<string[]>>[0]["query"];
const base = { data: undefined, error: null, isError: false, isLoading: false, refetch: vi.fn() } as unknown as Q;

test("loading shows the skeleton, not the content", () => {
  const { container } = render(<QueryState query={{ ...base, isLoading: true }}>{() => <p>content</p>}</QueryState>);
  expect(screen.queryByText("content")).not.toBeInTheDocument();
  expect(container.querySelector("[aria-busy]")).not.toBeNull();
});

test("error shows a friendly message and a working Retry", async () => {
  const refetch = vi.fn();
  render(<QueryState query={{ ...base, isError: true, error: new ApiError(500, "Traceback"), refetch }} errorTitle="Couldn't load memories.">{() => <p>content</p>}</QueryState>);
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load memories.");
  expect(screen.getByRole("alert")).toHaveTextContent("The server hit a problem");
  expect(screen.queryByText("Traceback")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(refetch).toHaveBeenCalled();
});

test("an empty result renders the empty state", () => {
  render(<QueryState query={{ ...base, data: [] }} isEmpty={(d) => d.length === 0} empty={<p>nothing yet</p>}>{() => <p>content</p>}</QueryState>);
  expect(screen.getByText("nothing yet")).toBeInTheDocument();
  expect(screen.queryByText("content")).not.toBeInTheDocument();
});

test("a failed refetch keeps showing data already on screen", () => {
  render(<QueryState query={{ ...base, data: ["a"], isError: true, error: new Error("boom") }}>{(d) => <p>{d.join(",")}</p>}</QueryState>);
  expect(screen.getByText("a")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
