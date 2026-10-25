// @vitest-environment jsdom
import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("jumps to a collapsed section and retains unsaved text without saving", async () => {
 const { fake } = renderApp("/settings"); const user = userEvent.setup();
 const name = await screen.findByRole("textbox", { name: "Name used in replies" });
 await user.type(name, "Keep my input");
 await user.click(screen.getByRole("button", { name: "Collapse all settings groups" }));
 await user.selectOptions(screen.getByRole("combobox", { name: "Jump to a setting" }), "settings-reply-name");
 expect((name.closest("details") as HTMLDetailsElement).open).toBe(true);
 expect(document.activeElement?.id).toBe("settings-reply-name");
 expect((name as HTMLInputElement).value).toBe("Keep my input");
 expect(fake.requests("PATCH", "/settings")).toHaveLength(0);
 await user.click(screen.getByRole("button", { name: "Collapse all settings groups" }));
 await user.selectOptions(screen.getByRole("combobox", { name: "Jump to a setting" }), "settings-reply-name");
 expect((name.closest("details") as HTMLDetailsElement).open).toBe(true);
});
