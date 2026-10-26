// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function setup(loseSave = false) {
  let prefs = { nudges: true, stuck_minutes: 5, hourly_cap: 3, excludes: ["private/**"], keep_days: 30 };
  const writes: { path: string; body: unknown }[] = [];
  const app = renderApp("/settings#settings-editors", {}, (fake) => {
    const original = fake.fetch;
    vi.spyOn(fake, "fetch").mockImplementation(async (input, init) => {
      const path = String(input).replace("/api/v1", "");
      if (path === "/ide/devices" && init?.method === "GET") return Response.json([]);
      if (path === "/ide/settings" && init?.method === "GET") return Response.json(prefs);
      if (path === "/ide/devices" && init?.method === "POST") {
        writes.push({ path, body: JSON.parse(String(init.body)) });
        return Response.json({ id: "editor-pair", name: "My editor", code: "K7Q2-M9XP", expires_at: "2099-10-24T10:10:00Z" }, { status: 201 });
      }
      if (path === "/ide/settings" && init?.method === "PUT") {
        const body = JSON.parse(String(init.body)); writes.push({ path, body }); prefs = body;
        if (loseSave) throw new TypeError("lost response");
        return Response.json(prefs);
      }
      return original(input, init);
    });
  });
  return { ...app, writes };
}

it("creates a one-time editor code only after an explicit action", async () => {
  const { writes } = setup(); const user = userEvent.setup();
  await screen.findByRole("button", { name: "Generate pairing code" });
  expect(screen.getByRole("link", { name: "Pair an editor" }).getAttribute("href")).toBe("#settings-editors");
  expect(writes).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Generate pairing code" }));
  await screen.findByText("K7Q2-M9XP");
  expect(writes).toEqual([{ path: "/ide/devices", body: { name: "My editor" } }]);
  expect(screen.getByText("Assistant: Pair with the assistant", { selector: "strong" })).toBeTruthy();
});

it("keeps an empty numeric draft editable and associates its correction with the field", async () => {
  const { writes } = setup(); const user = userEvent.setup();
  await user.click(await screen.findByText("Editor sharing preferences", { selector: "summary" }));
  const minutes = await screen.findByLabelText("After this many minutes");
  await user.clear(minutes);
  expect((minutes as HTMLInputElement).value).toBe("");
  await user.click(screen.getByRole("button", { name: "Save editor preferences" }));
  await waitFor(() => expect(minutes.getAttribute("aria-invalid")).toBe("true"));
  await waitFor(() => expect(document.activeElement).toBe(minutes));
  expect(writes).toHaveLength(0);
});

it("saves editor preferences using the server's actual types and limits", async () => {
  const { writes } = setup(); const user = userEvent.setup();
  await user.click(await screen.findByText("Editor sharing preferences", { selector: "summary" }));
  const field = await screen.findByLabelText("Offer a nudge when I seem stuck");
  await user.click(field);
  await user.clear(screen.getByLabelText("Never send these files"));
  await user.type(screen.getByLabelText("Never send these files"), "private/**\nsecrets/**");
  await user.click(screen.getByRole("button", { name: "Save editor preferences" }));
  await screen.findByText("Editor preferences saved.");
  expect(writes).toContainEqual({ path: "/ide/settings", body: { nudges: false, stuck_minutes: 5, hourly_cap: 3, excludes: ["private/**", "secrets/**"], keep_days: 30 } });
});

it("reads back an uncertain preference save instead of submitting it twice", async () => {
  const { writes } = setup(true); const user = userEvent.setup();
  await user.click(await screen.findByText("Editor sharing preferences", { selector: "summary" }));
  await user.click(await screen.findByLabelText("Offer a nudge when I seem stuck"));
  await user.click(screen.getByRole("button", { name: "Save editor preferences" }));
  await screen.findByText(/couldn't confirm/i);
  expect(screen.getByRole("button", { name: "Save editor preferences" }).hasAttribute("disabled")).toBe(true);
  await user.click(screen.getByRole("button", { name: "Check saved editor preferences" }));
  await waitFor(() => expect(writes).toHaveLength(1));
  expect((screen.getByLabelText("Offer a nudge when I seem stuck") as HTMLInputElement).checked).toBe(false);
});

it("keeps pairing discoverable when the running backend has no editor routes", async () => {
 renderApp("/settings#settings-editors", {}, fake => { fake.failNext("GET /ide/devices", {missing:true}); });
 await screen.findByText(/running assistant does not provide editor pairing yet/);
 expect(screen.getByRole("button",{name:"Generate pairing code"}).hasAttribute("disabled")).toBe(true);
 expect(screen.getByRole("link",{name:"Pair an editor"})).toBeTruthy();
});
