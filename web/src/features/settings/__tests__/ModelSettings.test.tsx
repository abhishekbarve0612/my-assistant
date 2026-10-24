// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "../../../api/errors";
import { getModelCatalog, getModelSettings, setPrimaryModel } from "../../../api/models";
import { ModelSettings } from "../ModelSettings";

vi.mock("../../../api/models", () => ({
  getModelCatalog: vi.fn(), getModelSettings: vi.fn(), setPrimaryModel: vi.fn(),
}));

const catalog = [
  { id: "daily", label: "Everyday", provider: "Example", ready: true, costKind: "free" as const },
  { id: "deep", label: "Deep work", provider: "Example", ready: true, costKind: "priced" as const },
  { id: "offline", label: "Unavailable model", provider: "Local", ready: false, costKind: "local" as const },
];

beforeEach(() => {
  vi.mocked(getModelCatalog).mockResolvedValue(catalog);
  vi.mocked(getModelSettings).mockResolvedValue({ primary: "daily" });
  vi.mocked(setPrimaryModel).mockResolvedValue(undefined);
});
afterEach(() => { cleanup(); vi.resetAllMocks(); });

describe("Model settings", () => {
  it("explains the configured model, serving model and fallback separately", async () => {
    vi.mocked(getModelSettings).mockResolvedValue({ primary: null, defaultPrimary: "offline", effective: catalog[2], serving: "daily-provider-model", fallback: catalog[0], stages: { background: catalog[0], light: catalog[0], policies: {} } });
    render(<ModelSettings providerMode="live" />);
    await screen.findByText("daily-provider-model");
    expect(screen.getByText(/Configured model: Unavailable model/)).toBeTruthy();
    expect(screen.getByText(/Fallback: Everyday/)).toBeTruthy();
    expect(screen.getByText(/Background: Everyday/)).toBeTruthy();
  });

  it("shows chat-only limitations and refuses unpriced paid choices", async () => {
    vi.mocked(getModelCatalog).mockResolvedValue([...catalog, { id: "unknown-price", label: "Price pending", provider: "Example", ready: true, costKind: "unpriced", tools: false }]);
    vi.mocked(getModelSettings).mockResolvedValue({ primary: "unknown-price" });
    render(<ModelSettings providerMode="live" />);
    await screen.findByText(/Chat only: this model cannot use notes/);
    expect(screen.getByText(/Paid replies are unavailable until a price is configured/)).toBeTruthy();
    expect((screen.getByRole("option", { name: /Price pending/ }) as HTMLOptionElement).disabled).toBe(true);
  });

  it("saves explicitly, confirms server state and announces the new saved model", async () => {
    const user = userEvent.setup();
    render(<ModelSettings providerMode="live" />);
    const select = await screen.findByRole("combobox", { name: "Primary chat model" });
    await user.selectOptions(select, "deep");
    expect(setPrimaryModel).not.toHaveBeenCalled();
    vi.mocked(getModelSettings).mockResolvedValue({ primary: "deep" });
    await user.click(screen.getByRole("button", { name: "Save model" }));
    await waitFor(() => expect(setPrimaryModel).toHaveBeenCalledWith("deep", expect.any(AbortSignal)));
    await screen.findByText("Model saved: Deep work.");
    expect(screen.getByRole("button", { name: "Save model" }).hasAttribute("disabled")).toBe(true);
  });

  it("retains a failed selection, then lets the owner discard it", async () => {
    const user = userEvent.setup();
    vi.mocked(setPrimaryModel).mockRejectedValue(new ApiError({ code: "invalid_model", message: "That model is no longer available." }, 422));
    render(<ModelSettings providerMode="live" />);
    const select = await screen.findByRole("combobox", { name: "Primary chat model" });
    await user.selectOptions(select, "deep");
    await user.click(screen.getByRole("button", { name: "Save model" }));
    await screen.findByText("That model is no longer available.");
    expect((select as HTMLSelectElement).value).toBe("deep");
    await user.click(screen.getByRole("button", { name: "Discard changes" }));
    expect((select as HTMLSelectElement).value).toBe("daily");
  });

  it("resets to the configured default with null", async () => {
    const user = userEvent.setup();
    render(<ModelSettings providerMode="demo" />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Primary chat model" }), "");
    vi.mocked(getModelSettings).mockResolvedValue({ primary: null });
    await user.click(screen.getByRole("button", { name: "Save model" }));
    await waitFor(() => expect(setPrimaryModel).toHaveBeenCalledWith(null, expect.any(AbortSignal)));
    expect(screen.getByText(/Demo mode is on/)).toBeTruthy();
  });

  it("preserves a saved model that disappeared from the catalog", async () => {
    vi.mocked(getModelSettings).mockResolvedValue({ primary: "retired" });
    render(<ModelSettings providerMode="live" />);
    const select = await screen.findByRole("combobox", { name: "Primary chat model" });
    expect((select as HTMLSelectElement).value).toBe("retired");
    expect(screen.getByText(/model is no longer listed/)).toBeTruthy();
    expect((screen.getByRole("option", { name: /Unavailable model/ }) as HTMLOptionElement).disabled).toBe(true);
  });

  it("offers recovery when model routes have not reached the local backend", async () => {
    const user = userEvent.setup();
    vi.mocked(getModelCatalog).mockRejectedValueOnce(new ApiError({ code: "route_missing", message: "Missing" }, 404));
    render(<ModelSettings providerMode="live" />);
    await screen.findByText(/Model selection is not available on this server/);
    await user.click(screen.getByRole("button", { name: "Retry models" }));
    await screen.findByRole("combobox", { name: "Primary chat model" });
  });

  it("does not report success when the saved state cannot be confirmed", async () => {
    const user = userEvent.setup();
    render(<ModelSettings providerMode="live" />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Primary chat model" }), "deep");
    vi.mocked(getModelSettings).mockRejectedValue(new Error("offline"));
    await user.click(screen.getByRole("button", { name: "Save model" }));
    await screen.findByText(/change was sent, but the saved model could not be confirmed/);
    expect(screen.queryByText("Model saved: Deep work.")).toBeNull();
    expect((screen.getByRole("button", { name: "Save model" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("recovers an unsaved choice after navigation without saving it to the server", async () => {
    const user = userEvent.setup();
    const first = render(<ModelSettings providerMode="live" />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Primary chat model" }), "deep");
    first.unmount();
    render(<ModelSettings providerMode="live" />);
    const select = await screen.findByRole("combobox", { name: "Primary chat model" });
    expect((select as HTMLSelectElement).value).toBe("deep");
    expect(screen.getByText("Recovered unsaved model choice.")).toBeTruthy();
    expect(setPrimaryModel).not.toHaveBeenCalled();
  });

  it("does not restore a stale draft over a changed saved selection", async () => {
    const user = userEvent.setup();
    const first = render(<ModelSettings providerMode="live" />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Primary chat model" }), "deep");
    first.unmount();
    vi.mocked(getModelSettings).mockResolvedValue({ primary: null });
    render(<ModelSettings providerMode="live" />);
    const select = await screen.findByRole("combobox", { name: "Primary chat model" });
    expect((select as HTMLSelectElement).value).toBe("");
    expect(screen.getByText(/saved model changed elsewhere/)).toBeTruthy();
  });

  it("prevents duplicate saves while a mutation is pending", async () => {
    const user = userEvent.setup();
    let finish!: () => void;
    vi.mocked(setPrimaryModel).mockReturnValue(new Promise<void>((resolve) => { finish = resolve; }));
    render(<ModelSettings providerMode="live" />);
    await user.selectOptions(await screen.findByRole("combobox", { name: "Primary chat model" }), "deep");
    vi.mocked(getModelSettings).mockResolvedValue({ primary: "deep" });
    await user.dblClick(screen.getByRole("button", { name: "Save model" }));
    expect(setPrimaryModel).toHaveBeenCalledTimes(1);
    finish();
    await screen.findByText("Model saved: Deep work.");
  });

  it("shows a useful empty catalog without fabricating options", async () => {
    vi.mocked(getModelCatalog).mockResolvedValue([]);
    vi.mocked(getModelSettings).mockResolvedValue({ primary: null });
    render(<ModelSettings providerMode="live" />);
    await screen.findByText(/No models are listed by this server/);
    expect(screen.getAllByRole("option")).toHaveLength(1);
  });
});
