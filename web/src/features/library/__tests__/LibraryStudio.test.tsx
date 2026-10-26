// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { FakeServer } from "../../../api/fake";
import { renderApp } from "../../../testing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function seedLibrary(fake: FakeServer) {
  const workspace = fake.addWorkspace("Distributed systems");
  const folder = fake.addFolder(workspace.id, "Consensus");
  const guide = fake.addNote(workspace.id, "study_guide", "Raft in ten minutes", "<h1>Raft</h1><p>Leader election.</p>", { parentId: folder.id });
  const mine = fake.addNote(workspace.id, "my_note", "My Raft notes", "Leaders win a majority of votes.");
  return { workspace, folder, guide, mine };
}

const tree = () => screen.findByRole("navigation", { name: "Library contents" });

describe("library studio", () => {
  it("moves focus into explicitly opened writing and returns to its trigger on cancel", async () => {
    const user = userEvent.setup();
    renderApp("/library", {}, fake => { seedLibrary(fake); });
    const trigger = await screen.findByRole("button", { name: "New note" });
    await user.click(trigger);
    expect(document.activeElement).toBe(screen.getByLabelText("Title"));
    await user.type(screen.getByLabelText("Your note"), "Keep my unfinished reasoning.");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(document.activeElement).toBe(trigger);
    await user.click(screen.getByRole("button", { name: "Resume draft" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Title"));
    expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("Keep my unfinished reasoning.");
  });

  it("opens note content in focus and restores the reader after cancelling an edit", async () => {
    const user = userEvent.setup();
    renderApp("/library", {}, fake => { const ids = seedLibrary(fake); return `/library/notes/${ids.mine.id}`; });
    const heading = await screen.findByRole("heading", { name: "My Raft notes" });
    await waitFor(() => expect(document.activeElement).toBe(heading));
    await user.click(screen.getByRole("button", { name: "Edit" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Title"));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "My Raft notes" })));
  });

  it("keeps study guides and my notes visibly distinct", async () => {
    let ids!: ReturnType<typeof seedLibrary>;
    renderApp("/library", {}, (fake) => { ids = seedLibrary(fake); });
    const contents = await tree();
    const guide = await within(contents).findByRole("link", { name: /Raft in ten minutes/ });
    const mine = within(contents).getByRole("link", { name: /My Raft notes/ });
    expect(guide.textContent).toContain("Study guide");
    expect(mine.textContent).toContain("My note");
    expect(guide.getAttribute("href")).toBe(`/library/notes/${ids.guide.id}`);
  });

  it("keeps a note's URL when it moves", async () => {
    const user = userEvent.setup();
    let ids!: ReturnType<typeof seedLibrary>;
    const { fake } = renderApp("/", {}, (fake) => { ids = seedLibrary(fake); return `/library/notes/${ids.mine.id}`; });
    expect(await screen.findByRole("heading", { level: 2, name: "My Raft notes" })).toBeTruthy();
    const contents = await tree();
    await user.click(within(contents).getByRole("button", { name: "Actions for My Raft notes" }));
    await user.selectOptions(within(contents).getByLabelText("Move to"), "Consensus");
    await user.click(within(contents).getByRole("button", { name: "Move" }));
    await waitFor(() => expect(fake.nodes.find((n) => n.id === ids.mine.id)?.parent_id).toBe(ids.folder.id));
    const link = await within(await tree()).findByRole("link", { name: /My Raft notes/ });
    expect(link.getAttribute("href")).toBe(`/library/notes/${ids.mine.id}`);
    expect(window.location.pathname).toBe(`/library/notes/${ids.mine.id}`);
    expect(screen.getByRole("heading", { level: 2, name: "My Raft notes" })).toBeTruthy();
  });

  it("shows stored HTML only inside an inert sandboxed frame", async () => {
    let noteId = "";
    renderApp("/", {}, (fake) => {
      const workspace = fake.addWorkspace("Hostile");
      noteId = fake.addNote(workspace.id, "study_guide", "Hostile guide", `<script>window.hacked = true</script><img src=x onerror="window.hacked = true"><form action="https://evil.test"><input name=q></form>`).id;
      return `/library/notes/${noteId}`;
    });
    const frame = (await screen.findByTitle("Hostile guide")) as HTMLIFrameElement;
    expect(frame.tagName).toBe("IFRAME");
    expect(frame.getAttribute("sandbox")).toBe("");
    expect(frame.getAttribute("src")).toMatch(new RegExp(`/api/v1/notes/${noteId}/revisions/[^/]+/view$`));
    expect(frame.hasAttribute("srcdoc")).toBe(false);
    expect(document.body.innerHTML).not.toContain("onerror");
    expect(document.querySelector("script, form[action]")).toBeNull();
    expect((window as unknown as { hacked?: boolean }).hacked).toBeUndefined();
  });

  it("keeps unsaved text when a note changed elsewhere, and offers to reconcile", async () => {
    const user = userEvent.setup();
    let ids!: ReturnType<typeof seedLibrary>;
    const { fake } = renderApp("/", {}, (fake) => { ids = seedLibrary(fake); return `/library/notes/${ids.mine.id}`; });
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    const editor = screen.getByLabelText("Your note");
    await user.clear(editor);
    await user.type(editor, "Leaders need a majority, and terms only go up.");
    fake.editElsewhere(ids.mine.id, "Edited in another tab.");
    await user.click(screen.getByRole("button", { name: "Save" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/changed/i);
    expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("Leaders need a majority, and terms only go up.");
    expect(screen.getByText("Edited in another tab.")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Save mine as the new version" }));
    await waitFor(() => expect(fake.nodes.find((n) => n.id === ids.mine.id)?.revisions.at(-1)?.content).toBe("Leaders need a majority, and terms only go up."));
    expect(fake.nodes.find((n) => n.id === ids.mine.id)?.revisions).toHaveLength(3);
  });

  it("writes a my note beside a study guide", async () => {
    const user = userEvent.setup();
    let ids!: ReturnType<typeof seedLibrary>;
    const { fake } = renderApp("/", {}, (fake) => { ids = seedLibrary(fake); return `/library/notes/${ids.guide.id}`; });
    await user.click(await screen.findByRole("button", { name: "Write my note on this" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Title"));
    expect(screen.getByTitle("Raft in ten minutes")).toBeTruthy();
    await user.type(screen.getByLabelText("Your note"), "Randomised timeouts avoid split votes.");
    expect(document.activeElement).toBe(screen.getByLabelText("Your note"));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(fake.nodes.filter((n) => n.kind === "my_note")).toHaveLength(2));
    const created = fake.nodes.filter((n) => n.kind === "my_note").at(-1)!;
    expect(created.title).toBe("Notes on Raft in ten minutes");
    expect(created.parent_id).toBe(ids.folder.id);
    expect(created.revisions[0]).toMatchObject({ format: "markdown", author: "owner" });
  });

  it("trashes and restores a note", async () => {
    const user = userEvent.setup();
    const { fake } = renderApp("/library", {}, (fake) => { seedLibrary(fake); });
    const contents = await tree();
    await user.click(within(contents).getByRole("button", { name: "Actions for My Raft notes" }));
    await user.click(within(contents).getByRole("button", { name: "Move to trash" }));
    await waitFor(() => expect(within(contents).queryByRole("link", { name: /My Raft notes/ })).toBeNull());
    await user.click(screen.getByRole("button", { name: /Trash \(1\)/ }));
    await user.click(screen.getByRole("button", { name: "Restore My Raft notes" }));
    expect(await within(await tree()).findByRole("link", { name: /My Raft notes/ })).toBeTruthy();
    expect(fake.nodes.every((n) => !n.trashed_at)).toBe(true);
  });

  it("explains a note that doesn't exist", async () => {
    renderApp("/library/notes/missing", {}, (fake) => { seedLibrary(fake); });
    expect(await screen.findByText(/note isn't here/i)).toBeTruthy();
  });
});

it("recovers writing beside a guide with its material revision after remount", async () => {
  const user = userEvent.setup();
  let ids!: ReturnType<typeof seedLibrary>;
  const first = renderApp("/", {}, (fake) => { ids = seedLibrary(fake); return `/library/notes/${ids.guide.id}`; });
  await user.click(await screen.findByRole("button", { name: "Write my note on this" }));
  await user.type(screen.getByLabelText("Your note"), "Draft beside Raft.");
  expect(JSON.stringify(localStorage)).toContain("Draft beside Raft.");
  first.unmount();
  const second = renderApp(`/library/notes/${ids.guide.id}`, {}, (fake) => { seedLibrary(fake); });
  expect((await screen.findByLabelText("Your note") as HTMLTextAreaElement).value).toBe("Draft beside Raft.");
  await user.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByRole("heading", { name: "Notes on Raft in ten minutes" });
  expect(second.fake.requests("POST", "/workspaces/").at(-1)?.body).toMatchObject({ operation: { against: [{ kind: "study_guide", id: ids.guide.id, revision: ids.guide.revisions[0].id }] } });
});

it("keeps the displayed guide revision when writing beside an older version", async () => {
  const user = userEvent.setup();
  let ids!: ReturnType<typeof seedLibrary>;
  const { fake } = renderApp("/", {}, (fake) => {
    ids = seedLibrary(fake);
    fake.editElsewhere(ids.guide.id, "<p>Updated leader election.</p>");
    return `/library/notes/${ids.guide.id}`;
  });
  const original = ids.guide.revisions[0].id;
  await user.selectOptions(await screen.findByLabelText("Version"), original);
  await user.click(screen.getByRole("button", { name: "Write my note on this" }));
  await user.type(screen.getByLabelText("Your note"), "Original version notes.");
  await user.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByRole("heading", { name: "Notes on Raft in ten minutes" });
  expect(fake.requests("POST", "/workspaces/").at(-1)?.body).toMatchObject({ operation: { against: [{ revision: original }] } });
});

it("ignores a late draft restore after the owner starts another note", async () => {
  const { render, act } = await import("@testing-library/react");
  const { LibraryStudio } = await import("../LibraryStudio");
  const { writeDraft, removeDraft } = await import("../../../drafts");
  const { FakeServer } = await import("../../../api/fake");
  const fake = new FakeServer();
  const workspace = fake.addWorkspace("Late restore");
  const old = fake.addNote(workspace.id, "my_note", "Old draft", "Old text.");
  writeDraft(`library-writing:${workspace.id}`, { kind: "edit", noteId: old.id });
  writeDraft(`note:${old.id}`, { title: "Old draft", text: "Unfinished old text.", base: old.revisions[0].id, format: "markdown" });
  let release!: (response: Response) => void;
  vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => input.endsWith(`/notes/${old.id}`) ? new Promise<Response>((resolve) => { release = resolve; }) : fake.fetch(input, init));
  render(<LibraryStudio workspaceId={workspace.id} noteId={null} onOpen={() => {}} />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "New note" }));
  await user.type(screen.getByLabelText("Your note"), "My new writing.");
  await act(async () => { release(await fake.fetch(`/api/v1/notes/${old.id}`)); });
  expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("My new writing.");
  removeDraft(`library-writing:${workspace.id}`);
  removeDraft(`note:${old.id}`);
  removeDraft(`note-new:${workspace.id}:new:root`);
});
