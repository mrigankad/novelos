import { describe, expect, it } from "vitest";
import { groupProviders } from "@/components/settings/connections-screen";
import type { ProviderInfo } from "@/lib/api/settings";

const p = (id: string, group: string, label = id): ProviderInfo => ({
  id, label, description: `${label} models`, fields: ["api_key", "default_model"], needs_key: true,
  default_base_url: "", default_model: "", help_url: "", group,
});

const list = [
  p("openrouter", "Gateways", "OpenRouter"),
  p("codex_cli", "CLI logins", "Codex login"),
  p("cerebras", "Inference hosts", "Cerebras"),
  p("anthropic", "Model makers", "Anthropic"),
  p("litellm", "Gateways", "LiteLLM proxy"),
];

describe("groupProviders", () => {
  it("orders groups and keeps providers in list order inside a group", () => {
    const out = groupProviders(list, "");
    expect(out.map(([g]) => g)).toEqual(["Model makers", "CLI logins", "Inference hosts", "Gateways"]);
    expect(out[3][1].map((x) => x.id)).toEqual(["openrouter", "litellm"]);
  });

  it("filters by label, id, description or group, case-insensitively", () => {
    expect(groupProviders(list, "CEREBRAS")).toEqual([["Inference hosts", [list[2]]]]);
    expect(groupProviders(list, "cli logins")[0][0]).toBe("CLI logins");
    expect(groupProviders(list, "codex_cli")[0][1]).toEqual([list[1]]);
  });

  it("returns nothing for a query that matches no provider", () => {
    expect(groupProviders(list, "zzz-no-match")).toEqual([]);
  });
});
