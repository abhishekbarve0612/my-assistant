// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Decision journal", () => {
  it("saves a decision with its assumptions and a review to-do, then reviews it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => `/workspaces/${f.addWorkspace("Career").id}/decisions`);
    await user.click(await screen.findByText("Write down a decision"));
    await user.type(screen.getByLabelText("What are you deciding?"), "Learn Kafka before system design?");
    await user.type(screen.getByLabelText("Options"), "Kafka first{enter}System design first");
    await user.selectOptions(screen.getByLabelText("Your choice"), "Kafka first");
    const save = screen.getByRole("button", { name: "Save decision" });
    expect((save as HTMLButtonElement).disabled).toBe(true); // no assumption yet
    await user.type(screen.getByLabelText("What you're assuming"), "Interviews ask about Kafka{enter}I have 3 weeks");
    await user.type(screen.getByLabelText("Review on (optional)"), "2026-11-12");
    await user.click(save);

    const card = await screen.findByRole("article", { name: "Learn Kafka before system design?" });
    const setup = screen.getByText("Write down a decision");
    expect(setup.closest("details")?.open).toBe(false);
    expect(document.activeElement).toBe(setup);
    expect(within(card).getByText("Review on 2026-11-12")).toBeTruthy();
    const todo = fake.actions.find((a) => a.title.startsWith("Review your decision"));
    expect(todo?.due_at).toContain("2026-11-12");

    await user.click(within(card).getByRole("button", { name: "Review it" }));
    await user.type(within(card).getByLabelText("What happened?"), "Two interviews asked about Kafka.");
    await user.click(within(card).getByRole("checkbox", { name: /I have 3 weeks/ }));
    await user.click(within(card).getByRole("button", { name: "Save review" }));
    const done = within(await screen.findByRole("region", { name: "Reviewed" })).getByRole("article");
    expect(within(done).getByText("(didn't hold)")).toBeTruthy();
    expect(todo?.state).toBe("completed");
  });
});
