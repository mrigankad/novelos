import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { FirstRunModel, MODEL_SETUP_SKIP_KEY, needsModelSetup } from "@/components/onboarding/first-run-model";
import { settingsApi, type Connection, type ProviderInfo } from "@/lib/api/settings";

vi.mock("@/lib/api/settings", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/settings")>();
  return {
    ...actual,
    settingsApi: {
      ...actual.settingsApi,
      connections: vi.fn(),
      providers: vi.fn(),
      create: vi.fn(),
      test: vi.fn(),
    },
  };
});

const providers: ProviderInfo[] = [
  { id: "claude_cli", label: "Claude Code login", description: "Uses your Claude subscription.", fields: ["default_model"],
    needs_key: false, default_base_url: "", default_model: "", help_url: "", group: "CLI logins" },
  { id: "anthropic", label: "Anthropic", description: "Claude models with an API key.", fields: ["api_key", "default_model"],
    needs_key: true, default_base_url: "", default_model: "claude-sonnet-5-5", help_url: "", group: "Model makers" },
  { id: "runway", label: "Runway", description: "Image generation.", fields: ["api_key"], needs_key: true,
    default_base_url: "", default_model: "", help_url: "", group: "Image and audio" },
];

const detected = [{ provider: "claude_cli", label: "Claude Code login", base_url: "", reason: "The claude CLI is installed on this machine." }];

beforeEach(() => {
  localStorage.clear();
  vi.mocked(settingsApi.providers).mockResolvedValue(providers);
  vi.mocked(settingsApi.connections).mockResolvedValue({ connections: [], detected });
  vi.mocked(settingsApi.create).mockResolvedValue({
    id: "c1", provider: "claude_cli", label: "Claude Code login", base_url: "", default_model: "", is_default: true,
    has_key: false, key_last4: "", created_at: null,
  } as Connection);
});

function renderPicker(props: Partial<Parameters<typeof FirstRunModel>[0]> = {}) {
  const onContinue = vi.fn();
  const onSkip = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <FirstRunModel onContinue={onContinue} onSkip={onSkip} {...props} />
    </QueryClientProvider>,
  );
  return { onContinue, onSkip };
}

test("a connection that only exists for image or audio does not count as a writing model", () => {
  const conn = (provider: string) => ({ id: provider, provider, label: provider, base_url: "", default_model: "", is_default: false, has_key: false, key_last4: "", created_at: null });
  expect(needsModelSetup([], providers)).toBe(true);
  expect(needsModelSetup([conn("runway")], providers)).toBe(true);
  expect(needsModelSetup([conn("anthropic")], providers)).toBe(false);
});

test("choose a sign-in found on this machine, test it, then continue", async () => {
  vi.mocked(settingsApi.test).mockResolvedValue({ ok: true, latency_ms: 120, model: "sonnet", sample: "Hello", error: null });
  const { onContinue } = renderPicker();

  expect(await screen.findByText("The claude CLI is installed on this machine.")).toBeInTheDocument();
  const cont = screen.getByRole("button", { name: "Continue to the library" });
  expect(cont).toBeDisabled();

  await userEvent.click(screen.getByRole("button", { name: "Use this" }));
  await waitFor(() => expect(settingsApi.create).toHaveBeenCalledWith({ provider: "claude_cli", base_url: "" }));
  await waitFor(() => expect(settingsApi.test).toHaveBeenCalledWith("c1"));
  expect(await screen.findByText(/Answered in 120 ms as sonnet/)).toBeInTheDocument();

  await waitFor(() => expect(cont).toBeEnabled());
  await userEvent.click(cont);
  expect(onContinue).toHaveBeenCalledTimes(1);
});

test("a failed test keeps the library step closed and shows the reason", async () => {
  vi.mocked(settingsApi.test).mockResolvedValue({ ok: false, latency_ms: 5, model: "", error: "The key was refused.", });
  renderPicker();
  await userEvent.click(await screen.findByRole("button", { name: "Use this" }));
  expect(await screen.findByText("The key was refused.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Continue to the library" })).toBeDisabled();
});

test("skipping stores the choice and tells the library", async () => {
  const { onSkip } = renderPicker();
  await userEvent.click(await screen.findByRole("button", { name: "Skip for now" }));
  expect(onSkip).toHaveBeenCalledTimes(1);
  expect(localStorage.getItem(MODEL_SETUP_SKIP_KEY)).toBe("1");
});

test("the API key catalogue lists key providers only, grouped, and searchable", async () => {
  renderPicker();
  const group = await screen.findByLabelText("Model makers");
  expect(group).toHaveTextContent("Anthropic");
  expect(screen.queryByText("Runway")).not.toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Search providers"), "zzz");
  expect(screen.getByText(/No provider matches/)).toBeInTheDocument();
});
