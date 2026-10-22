// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FAKE_PASSPHRASE } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("access", () => {
  it("never asks for a passphrase on loopback", async () => {
    renderApp("/");
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
    expect(screen.queryByLabelText("Passphrase")).toBeNull();
  });

  it("shows only the login page off loopback until the passphrase is right", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/today", { mode: "login" });
    const field = await screen.findByLabelText("Passphrase");
    expect(screen.queryByRole("navigation", { name: "Primary" })).toBeNull();

    await user.type(field, "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect((await screen.findByRole("alert")).textContent).toContain("isn't right");
    expect((field as HTMLInputElement).value).toBe("wrong");

    await user.clear(field);
    await user.type(field, FAKE_PASSPHRASE);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeTruthy();
    expect(fake.requests("POST", "/auth/login")).toHaveLength(2);
  });

  it("returns to the login page when the session expires", async () => {
    renderApp("/settings", { mode: "login" }, (fake) => {
      fake.authenticated = true;
      fake.failNext("GET /settings", { status: 401, code: "unauthenticated", message: "Sign in to continue." });
    });
    expect(await screen.findByLabelText("Passphrase")).toBeTruthy();
  });
});
