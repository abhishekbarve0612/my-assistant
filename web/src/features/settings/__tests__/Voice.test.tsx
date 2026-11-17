// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Voice", () => {
  it("picks an optional voice on top of directness", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings#settings-voice");
    const socratic = await screen.findByRole("radio", { name: /Socratic/ });
    await user.click(socratic);
    await waitFor(() => expect(fake.settings.voice).toBe("socratic"));
    expect(fake.settings.directness).toBe("direct");
  });
});
