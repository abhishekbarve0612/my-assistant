// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Look back", () => {
  it("sets how often, and every number opens to the records behind it", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/", {}, (f) => {
      f.focus.nextLookBack = [
        { key: "misconceptions_resolved", label: "Mistakes marked fixed", value: 1, records: [{ kind: "misconception", id: "m1", label: "HashMap keeps order" }] },
        { key: "interview_correctness", label: "Interview: correctness, average of 4", value: 3, previous: 2, disputed: 1,
          evidence: "Scored by a review that quotes your answers", records: [{ kind: "interview_score", id: "s1", label: "Scored 3 of 4" }] },
        { key: "workshops_finished", label: "Workshops finished", value: 0, records: [] },
      ];
      return "/me";
    });
    const section = await screen.findByRole("region", { name: "Look back" });
    await user.click(await within(section).findByLabelText("Every two weeks"));
    await waitFor(() => expect(fake.focus.lookbackEvery).toBe(14));

    await user.click(within(section).getByRole("button", { name: "Look back now" }));
    const card = await within(section).findByRole("article", { name: /Look back/ });
    expect(within(card).queryByText("Workshops finished")).toBeNull(); // zero figures stay out
    expect(within(card).getByText("(before: 2)")).toBeTruthy();
    expect(within(card).getByText(/1 disputed, left out/)).toBeTruthy();
    await user.click(within(card).getByText("Mistakes marked fixed"));
    expect(within(card).getByText("HashMap keeps order")).toBeTruthy();
  });
});
