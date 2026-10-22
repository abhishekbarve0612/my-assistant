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
    expect(screen.getByTitle("Raft in ten minutes")).toBeTruthy();
    await user.type(screen.getByLabelText("Your note"), "Randomised timeouts avoid split votes.");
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
