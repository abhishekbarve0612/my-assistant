import { render } from "@testing-library/react";
import { vi } from "vitest";
import App from "./App";
import { FakeServer, type FakeOptions } from "./api/fake";

/** Renders the whole app at `path` against a fresh in-memory API. A seed may return the path. */
export function renderApp(path = "/", options: FakeOptions = {}, seed?: (fake: FakeServer) => string | void) {
  const fake = new FakeServer(options);
  path = seed?.(fake) ?? path;
  vi.stubGlobal("fetch", fake.fetch);
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  Element.prototype.scrollIntoView = vi.fn();
  window.history.replaceState(null, "", path);
  return { fake, ...render(<App />) };
}

/** A workspace with one thread, for conversation tests. */
export function seedThread(fake: FakeServer) {
  const workspace = fake.addWorkspace("Distributed systems");
  const thread = fake.addThread(workspace.id, "Raft leader election");
  return { workspace, thread };
}
