// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "../../../testing";
import { TOKEN_KEY, bookmarklet } from "../bookmarklet";

const PAGE = { type: "assistant-capture", url: "https://course.example/raft/3", title: "Lesson 3: Leader election", text: "Raft elects a leader.\nA majority is needed.", selection: false };

beforeEach(() => { localStorage.clear(); Object.defineProperty(window, "opener", { value: window, configurable: true }); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); Object.defineProperty(window, "opener", { value: null, configurable: true }); });

const send = (data: unknown, origin = "https://course.example") =>
  act(() => { window.dispatchEvent(new MessageEvent("message", { data, origin, source: window })); });

describe("Capture from the browser", () => {
  it("sets up this device and offers a bookmarklet that carries no secret", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/settings");
    await user.click(await screen.findByRole("button", { name: "Set up this device" }));
    await waitFor(() => expect(localStorage.getItem(TOKEN_KEY)).toBe(fake.captureDevices[0].token));
    const link = await screen.findByText("Save to assistant");
    const href = link.getAttribute("href") ?? "";
    expect(href.startsWith("javascript:")).toBe(true);
    expect(decodeURIComponent(href)).toContain(JSON.stringify(window.location.origin));
    expect(href).not.toContain(fake.captureDevices[0].token);
    await user.click(screen.getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(fake.captureDevices[0].revoked).toBe(true));
  });

  it("previews exactly what it saves, without cookies", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/capture", {}, (f) => {
      f.addWorkspace("Distributed systems");
      f.captureDevices.push({ id: "cd1", name: "Computer", created_at: "2026-10-23T00:00:00Z", last_used_at: null, token: "tok-1", revoked: false });
      localStorage.setItem(TOKEN_KEY, "tok-1");
    });
    expect(await screen.findByText(/Waiting for the page/)).toBeTruthy();
    send(PAGE);
    expect(await screen.findByText("Lesson 3: Leader election")).toBeTruthy();
    expect(screen.getByLabelText("Text to save").textContent).toBe(PAGE.text);
    await waitFor(() => expect((screen.getByRole("button", { name: "Save as a source" }) as HTMLButtonElement).disabled).toBe(false));
    await user.click(screen.getByRole("button", { name: "Save as a source" }));
    expect(await screen.findByText(/Saved “Lesson 3: Leader election” to Distributed systems/)).toBeTruthy();
    const [saved] = fake.captures;
    expect(saved.body.text).toBe(PAGE.text);
    expect(saved.body.url).toBe(PAGE.url);
    expect(saved.credentials).toBe("omit");
  });

  it("can save a preview directly into an encrypted study track", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/capture", {}, (f) => {
      f.studyCaptureTracks.push({ id: "track-1", title: "30-day systems prep" });
      f.captureDevices.push({ id: "cd1", name: "Computer", created_at: "2026-10-23T00:00:00Z", last_used_at: null, token: "tok-1", revoked: false });
      localStorage.setItem(TOKEN_KEY, "tok-1");
    });
    await screen.findByText(/Waiting for the page/);
    send(PAGE);
    await screen.findByText("Lesson 3: Leader election");
    await user.selectOptions(screen.getByLabelText("Save as"), "study");
    expect(await screen.findByText("30-day systems prep")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Save to encrypted study track" }));
    expect(await screen.findByText(/Saved “Lesson 3: Leader election” to the encrypted study track/)).toBeTruthy();
    expect(fake.captures[0].body).toMatchObject({
      track_id: "track-1",
      url: PAGE.url,
      text: PAGE.text,
      request_id: expect.any(String),
    });
    expect(fake.captures[0].credentials).toBe("omit");
  });

  it("refuses a page whose claimed address doesn't match where the message came from", async () => {
    renderApp("/capture", {}, (f) => {
      f.captureDevices.push({ id: "cd1", name: "Computer", created_at: "2026-10-23T00:00:00Z", last_used_at: null, token: "tok-1", revoked: false });
      localStorage.setItem(TOKEN_KEY, "tok-1");
    });
    await screen.findByText(/Waiting for the page/);
    send(PAGE, "https://evil.example");
    expect(await screen.findByText(/didn't match where it came from/)).toBeTruthy();
  });

  it("forgets a revoked key and says how to set capture up again", async () => {
    renderApp("/capture", {}, () => { localStorage.setItem(TOKEN_KEY, "revoked-token"); });
    expect(await screen.findByText(/Capture was turned off for this device/)).toBeTruthy();
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull();
  });

  it("runs as a bookmarklet: opens the app's page, then hands over the page only to that origin", () => {
    const app = "http://mac.tail.ts.net";
    const open = vi.fn(() => window);
    vi.stubGlobal("open", open);
    const post = vi.spyOn(window, "postMessage").mockImplementation(() => {});
    document.title = "Lesson 3";
    document.body.innerHTML = "<main>Raft elects a leader.</main>";
    new Function(decodeURIComponent(bookmarklet(app)).slice("javascript:".length))();
    expect(open).toHaveBeenCalledWith(`${app}/capture`, "assistant-capture", expect.any(String));
    send("assistant-capture-ready", "https://somewhere-else.example");
    expect(post).not.toHaveBeenCalled();  // only the app's own page gets the text
    send("assistant-capture-ready", app);
    expect(post).toHaveBeenCalledWith(
      expect.objectContaining({ type: "assistant-capture", title: "Lesson 3", selection: false }), app,
    );
    post.mockRestore();
  });
});

describe("Chrome extension setup", () => {
  it("makes a key for the extension and shows it once", async () => {
    const user = userEvent.setup();
    renderApp("/settings");
    await user.click(await screen.findByRole("button", { name: "Set up the Chrome extension" }));
    expect(await screen.findByText(/Key for the extension \(shown once\)/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Copy key" })).toBeTruthy();
    expect(await screen.findByText(/Chrome extension, added/)).toBeTruthy();
  });
});
