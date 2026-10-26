// @vitest-environment jsdom
import { act, cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
import { navigate } from "../../../router";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function openNote(query = "") {
  let id = "", original = "", current = "";
  const app = renderApp("/", {}, (fake) => {
    const workspace = fake.addWorkspace("Versions");
    const note = fake.addNote(workspace.id, "study_guide", "Versioned guide", "Original.");
    id = note.id; original = note.revisions[0].id;
    fake.editElsewhere(id, "Current."); current = note.revisions[1].id;
    return `/library/notes/${id}${query}`;
  });
  return { ...app, id, original, current };
}

it("changes the displayed revision when only the citation query changes, including history navigation", async () => {
  const { id, original, current } = openNote();
  const frame = await screen.findByTitle("Versioned guide");
  expect(frame.getAttribute("src")).toContain(`/revisions/${current}/view`);
  act(() => navigate(`/library/notes/${id}?revision=${original}`));
  await waitFor(() => expect(screen.getByTitle("Versioned guide").getAttribute("src")).toContain(`/revisions/${original}/view`));
  act(() => {
    window.history.replaceState(null, "", `/library/notes/${id}?revision=${current}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await waitFor(() => expect(screen.getByTitle("Versioned guide").getAttribute("src")).toContain(`/revisions/${current}/view`));
});

it("never substitutes the current version for an unavailable cited revision", async () => {
  openNote("?revision=deleted-version");
  await screen.findByText(/requested version isn't available/i);
  expect(document.activeElement).toBe(screen.getByRole("region", { name: "Note content" }));
  expect(screen.queryByTitle("Versioned guide")).toBeNull();
  await userEvent.setup().click(screen.getByRole("button", { name: "Open current version" }));
  expect(await screen.findByTitle("Versioned guide")).toBeTruthy();
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Versioned guide" })));
  expect(new URLSearchParams(window.location.search).has("revision")).toBe(false);
});

it("records manual version selection in the URL without dropping review context", async () => {
  const { original } = openNote("?review=review-123&mark=mark-456#context");
  await userEvent.setup().selectOptions(await screen.findByLabelText("Version"), original);
  expect(document.activeElement).toBe(screen.getByLabelText("Version"));
  const query = new URLSearchParams(window.location.search);
  expect(query.get("revision")).toBe(original);
  expect(query.get("review")).toBe("review-123");
  expect(query.get("mark")).toBe("mark-456");
  expect(window.location.hash).toBe("#context");
});
