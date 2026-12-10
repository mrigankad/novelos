import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ConnectionsScreen } from "@/components/settings/connections-screen";

vi.mock("@/components/settings/ollama-card", () => ({ OllamaCard: () => null }));
vi.mock("@/components/settings/add-connection-sheet", () => ({ AddConnectionSheet: () => null }));
vi.mock("@/lib/api/settings", () => ({
  settingsKeys: { providers: ["settings", "providers"], connections: ["settings", "connections"] },
  settingsApi: {
    providers: async () => [{
      id: "openai", label: "OpenAI", description: "", fields: [], needs_key: true,
      default_base_url: "", default_model: "", help_url: "",
    }],
    connections: async () => ({
      connections: [{
        id: "c1", provider: "openai", label: "OpenAI", base_url: "", default_model: "gpt", is_default: false,
        has_key: true, key_last4: "1234", created_at: null,
      }],
      detected: [],
    }),
    test: async () => ({ ok: true, latency_ms: 1 }),
    setDefault: async () => ({}),
    remove: async () => ({}),
  },
}));

function renderScreen() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><ConnectionsScreen /></QueryClientProvider>);
}

// The screen loads its providers and connections through React Query; allow for a slow jsdom under load.
const findTrigger = () => screen.findByRole("button", { name: "OpenAI options" }, { timeout: 5000 });

async function openMenu() {
  const trigger = await findTrigger();
  await userEvent.click(trigger);
  return trigger;
}

test("the options button announces a menu and its expanded state", async () => {
  renderScreen();
  const trigger = await findTrigger();
  expect(trigger).toHaveAttribute("aria-haspopup", "menu");
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("menu", { name: "OpenAI actions" })).toBeInTheDocument();
  expect(trigger).toHaveAttribute("aria-controls", screen.getByRole("menu").id);
});

test("opening focuses the first item; arrows cycle; Escape closes and returns focus", async () => {
  renderScreen();
  const trigger = await openMenu();
  const test_ = screen.getByRole("menuitem", { name: "Test" });
  await waitFor(() => expect(test_).toHaveFocus());
  await userEvent.keyboard("{ArrowUp}");
  expect(screen.getByRole("menuitem", { name: "Remove" })).toHaveFocus();
  await userEvent.keyboard("{ArrowDown}");
  expect(test_).toHaveFocus();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  expect(trigger).toHaveAttribute("aria-expanded", "false");
  expect(trigger).toHaveFocus();
});

test("a click outside closes the menu", async () => {
  renderScreen();
  await openMenu();
  expect(screen.getByRole("menu")).toBeInTheDocument();
  await userEvent.click(document.body);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});

test("clicking the trigger again closes it", async () => {
  renderScreen();
  const trigger = await openMenu();
  await userEvent.click(trigger);
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});
