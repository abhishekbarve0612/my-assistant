// @vitest-environment jsdom
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });
function setup(local = true) {
  const { fake } = renderApp("/settings");
  let saved = { enabled: false, voice: null as string | null, speed: 1, auto_read: false, language: null as string | null };
  let fail = false;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input).endsWith("/settings/voice")) {
      if (fail) { fail = false; return Response.json({ code: "invalid", message: "Voice choice was refused." }, { status: 422 }); }
      saved = { ...saved, ...JSON.parse(String(init?.body)) }; return Response.json(saved);
    }
    if (String(input).endsWith("/voice")) return Response.json({ settings: saved, server: { configured: local, reachable: local, fallback: local ? null : "browser", voices: local ? [{ id: "af_heart", label: "Heart" }] : [] } });
    return fake.fetch(input, init);
  });
  return { saved: () => saved, failNext: () => { fail = true; } };
}
it("saves voice, speed, language and automatic reading only after explicit submission", async () => {
  const user = userEvent.setup();
  const server = setup();
  const section = await screen.findByRole("region", { name: "Voice" });
  await user.click(await within(section).findByLabelText("Enable voice features"));
  await user.selectOptions(within(section).getByLabelText("Spoken voice"), "af_heart");
  await user.selectOptions(within(section).getByLabelText("Speaking speed"), "1.25");
  await user.selectOptions(within(section).getByLabelText("Speech language"), "hi");
  await user.click(within(section).getByLabelText("Read new replies automatically"));
  expect(server.saved().enabled).toBe(false);
  await user.click(within(section).getByRole("button", { name: "Save voice settings" }));
  await within(section).findByText("Voice settings saved.");
  expect(server.saved()).toEqual({ enabled: true, voice: "af_heart", speed: 1.25, auto_read: true, language: "hi" });
});
it("keeps a refused voice selection available for correction", async () => {
  const user = userEvent.setup();
  const server = setup();
  const section = await screen.findByRole("region", { name: "Voice" });
  await user.selectOptions(await within(section).findByLabelText("Speaking speed"), "1.5");
  server.failNext();
  await user.click(within(section).getByRole("button", { name: "Save voice settings" }));
  await within(section).findByText("Voice choice was refused.");
  expect((within(section).getByLabelText("Speaking speed") as HTMLSelectElement).value).toBe("1.5");
  expect(server.saved().speed).toBe(1);
});
it("identifies browser fallback without pretending the local speech server is ready", async () => {
  setup(false);
  const section = await screen.findByRole("region", { name: "Voice" });
  await within(section).findByText("Browser read-aloud");
  expect((within(section).getByLabelText("Spoken voice") as HTMLSelectElement).disabled).toBe(true);
  expect(within(section).getByRole("button", { name: "Check voice connection" })).toBeTruthy();
});

it("recovers unsaved voice choices after navigation without saving them", async () => {
  const user = userEvent.setup(); const server = setup();
  await user.selectOptions(await screen.findByLabelText("Speaking speed"), "1.5");
  await user.click(screen.getByRole("link", { name: "Library" }));
  await screen.findByRole("heading", { name: "Library", level: 1 });
  await user.click(screen.getByRole("link", { name: "Settings" }));
  expect((await screen.findByLabelText("Speaking speed") as HTMLSelectElement).value).toBe("1.5");
  expect(server.saved().speed).toBe(1);
});

it("does not restore a voice draft over settings changed elsewhere", async () => {
  const user = userEvent.setup(); const server = setup();
  await user.selectOptions(await screen.findByLabelText("Speaking speed"), "1.5");
  await user.click(screen.getByRole("link", { name: "Library" }));
  await screen.findByRole("heading", { name: "Library", level: 1 });
  server.saved().speed = .75;
  await user.click(screen.getByRole("link", { name: "Settings" }));
  expect((await screen.findByLabelText("Speaking speed") as HTMLSelectElement).value).toBe("0.75");
  await screen.findByText(/Saved voice settings changed elsewhere/);
});
