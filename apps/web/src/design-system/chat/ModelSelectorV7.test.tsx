import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ModelSelectorV7 } from "./ModelSelectorV7";
import type { DiscoveredModel } from "../../features/providers/hooks/useCapabilities";

const models: DiscoveredModel[] = ["claude", "experiential"].map((provider) => ({
  id: "shared-model", name: `${provider} model`, provider,
  tier: "standard", configured: true, description: "Configured model",
}));

describe("model picker", () => {
  it("renders outside clipping ancestors without changing their scroll position", () => {
    const view=render(<div style={{overflow:"hidden",height:50}}><ModelSelectorV7 models={models} onSelectAuto={vi.fn()} onSelectModel={vi.fn()}/></div>);
    fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
    const menu=screen.getByRole("menu");
    expect(menu.parentElement).toBe(document.body);
    expect(view.container.contains(menu)).toBe(false);
    expect(menu).toHaveStyle({position:"fixed"});
  });
  it("recognizes the persisted Gemini request mode in the discovery catalog", () => {
    render(<ModelSelectorV7 models={[{ ...models[0], provider: "gemini", name: "Configured Gemini" }]}
      selectedModelId="shared-model" selectedProviderId="real" isAutoRouter={false}
      onSelectAuto={vi.fn()} onSelectModel={vi.fn()} />);
    expect(screen.getByTestId("composer-model-selector-btn")).toHaveTextContent("Configured Gemini");
    fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
    expect(screen.getByRole("menuitemradio", { name: /Configured Gemini/ })).toHaveAttribute("aria-checked", "true");
  });

  it("pins a model by provider as well as model ID", () => {
    render(<ModelSelectorV7 models={models} selectedModelId="shared-model" selectedProviderId="experiential"
      isAutoRouter={false} onSelectAuto={vi.fn()} onSelectModel={vi.fn()} />);
    fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
    expect(screen.getByRole("menuitemradio", { name: /experiential model/ })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("menuitemradio", { name: /claude model/ })).toHaveAttribute("aria-checked", "false");
  });

  it("supports arrow navigation and restores trigger focus on Escape", () => {
    render(<ModelSelectorV7 models={models} onSelectAuto={vi.fn()} onSelectModel={vi.fn()} />);
    const trigger = screen.getByTestId("composer-model-selector-btn");
    fireEvent.click(trigger);
    const options = screen.getAllByRole("menuitemradio");
    expect(options[0]).toHaveFocus();
    fireEvent.keyDown(options[0], { key: "ArrowDown" });
    expect(options[1]).toHaveFocus();
    fireEvent.keyDown(options[1], { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("allows an explicit retry of a configured provider that failed its last request", () => {
    const select = vi.fn();
    render(<ModelSelectorV7 models={[models[1]]} providers={[{
      id: "experiential", name: "Experiential", configured: true, defaultModel: "shared-model",
      allowedModels: ["shared-model"], protocol: "openai-compatible", health: "unavailable",
    }]} onSelectAuto={vi.fn()} onSelectModel={select} />);
    fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
    const option = screen.getByRole("menuitemradio", { name: /experiential model/ });
    expect(option).toBeEnabled();
    fireEvent.click(option);
    expect(select).toHaveBeenCalledWith(expect.objectContaining({id:"shared-model", provider:"experiential"}));
  });
});

it("offers Fast Chat only for configured matching models and waits for a click", () => {
  const select = vi.fn();
  const fast = { ...models[0], provider: "xkiro", id: "minimax/minimax-m2.5-highspeed" };
  const backup = { ...fast, id: "deepseek/deepseek-v3.2" };
  const picker = (choices: DiscoveredModel[]) =>
    <ModelSelectorV7 models={choices} onSelectAuto={vi.fn()} onSelectModel={select}
      selectedModelId={models[0].id} selectedProviderId="claude" isAutoRouter={false} />;
  const view = render(picker([{ ...fast, configured: false }]));
  fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
  expect(screen.queryByText("Fast Chat")).toBeNull();
  view.rerender(picker([backup, fast]));
  expect(select).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Fast Chat"));
  expect(select).toHaveBeenCalledWith(fast);
  view.rerender(picker([backup]));
  fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
  fireEvent.click(screen.getByText("Fast Chat"));
  expect(select).toHaveBeenLastCalledWith(backup);
});


it.each(["non-preferred", "provider-disabled", "backend-disconnected"])(
  "hides Fast Chat for %s", (condition) => {
    const fast: DiscoveredModel = { ...models[0], provider: "xkiro",
      id: condition === "non-preferred" ? "qwen/qwen3.8-max:free" : "minimax/minimax-m2.5-highspeed" };
    render(<ModelSelectorV7 models={[fast]} onSelectAuto={vi.fn()} onSelectModel={vi.fn()}
      backendConnected={condition !== "backend-disconnected"}
      providers={[{ id: "xkiro", name: "xKiro", configured: condition !== "provider-disabled",
        defaultModel: fast.id, allowedModels: [fast.id], protocol: "openai-compatible" }]} />);
    fireEvent.click(screen.getByTestId("composer-model-selector-btn"));
    expect(screen.queryByText("Fast Chat")).toBeNull();
  },
);
