import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import MemoryScreen from "@/components/agents/memory-screen";
import { agentsApi } from "@/lib/api/agents";
import { ApiError } from "@/lib/api";

function renderScreen() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryScreen projectId="p1" /></QueryClientProvider>);
}

afterEach(() => { vi.restoreAllMocks(); });

test("a failed memory fetch shows an error with Retry, not the empty state", async () => {
  vi.spyOn(agentsApi, "list").mockResolvedValue([]);
  vi.spyOn(agentsApi, "memory").mockRejectedValue(new ApiError(500, "Traceback"));
  renderScreen();
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Couldn't load memories.");
  expect(alert).toHaveTextContent("The server hit a problem");
  expect(screen.queryByText("Nothing remembered yet")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
});

test("while memories load a skeleton shows, not the empty state", () => {
  vi.spyOn(agentsApi, "list").mockResolvedValue([]);
  vi.spyOn(agentsApi, "memory").mockReturnValue(new Promise(() => {}));
  renderScreen();
  expect(screen.queryByText("Nothing remembered yet")).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

test("an empty result shows the empty state", async () => {
  vi.spyOn(agentsApi, "list").mockResolvedValue([]);
  vi.spyOn(agentsApi, "memory").mockResolvedValue([]);
  renderScreen();
  expect(await screen.findByText("Nothing remembered yet")).toBeInTheDocument();
});
