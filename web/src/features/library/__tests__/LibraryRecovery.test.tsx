// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
import { LibraryView } from "../LibraryView";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("offers a workspace retry instead of an endless library spinner", async () => {
  const user = userEvent.setup();
  const retry = vi.fn().mockResolvedValue(undefined);
  render(<LibraryView route={{ area: "library", noteId: null, folderId: null }} data={{
    workspaces: null, workspacesError: "Can't reach the assistant server.", reloadWorkspaces: retry,
    addWorkspace: vi.fn(), providerMode: "demo",
  }} />);
  await user.click(screen.getByRole("button", { name: "Retry workspaces" }));
  expect(retry).toHaveBeenCalledTimes(1);
  expect(screen.queryByText("Loading library workspaces…")).toBeNull();
});

it("does not open a different workspace when a direct note link fails to resolve", async () => {
  const user = userEvent.setup();
  let correctWorkspace = "";
  const { fake } = renderApp("/", {}, (fake) => {
    fake.addWorkspace("First workspace");
    const workspace = fake.addWorkspace("Correct workspace");
    correctWorkspace = workspace.id;
    const note = fake.addNote(workspace.id, "my_note", "My linked note", "This belongs in the correct workspace.");
    fake.failNext(`GET /notes/${note.id}`, { network: true });
    return `/library/notes/${note.id}`;
  });
  await screen.findByText(/Couldn't open this note/);
  expect(fake.requests("GET", "/workspaces/").filter((entry) => entry.path.endsWith("/library"))).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Retry note" }));
  await screen.findByRole("heading", { name: "My linked note", level: 2 });
  expect((screen.getByLabelText("Subject") as HTMLSelectElement).value).toBe(correctWorkspace);
});

it('follows the subject query again when browser Back restores a saved-reading link', async () => {
  const user = userEvent.setup();
  let first = '', second = '';
  renderApp('/', {}, fake => { first = fake.addWorkspace('First subject').id; second = fake.addWorkspace('Second subject').id; return `/library?workspace=${first}`; });
  const picker = await screen.findByLabelText('Subject');
  expect((picker as HTMLSelectElement).value).toBe(first);
  await user.selectOptions(picker, second);
  expect((picker as HTMLSelectElement).value).toBe(second);
  window.history.back();
  await waitFor(() => expect((screen.getByLabelText('Subject') as HTMLSelectElement).value).toBe(first));
});
