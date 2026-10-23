// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { FakeServer } from "../../../api/fake";
import { getNote } from "../../../api/client";
import { NoteEditor } from "../NoteEditor";

afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllGlobals(); });

it("recovers note text with its old base revision and clears it after a successful save", async () => {
  const fake = new FakeServer();
  vi.stubGlobal("fetch", fake.fetch);
  const workspace = fake.addWorkspace("Study");
  const original = fake.addNote(workspace.id, "my_note", "My draft", "Saved version");
  const note = await getNote(original.id);
  const apply = vi.fn().mockResolvedValue({ id: note.id, note_revision: "new", library_revision: "tree", href: "", notice: "Saved" });
  const props = { target: { kind: "edit" as const, note }, apply, onSaved: vi.fn(), onCancel: vi.fn() };
  const first = render(<NoteEditor {...props} />);
  const user = userEvent.setup();
  await user.clear(screen.getByLabelText("Your note"));
  await user.type(screen.getByLabelText("Your note"), "Unfinished explanation");
  first.unmount();
  fake.editElsewhere(note.id, "A newer saved version");
  const latest = await getNote(note.id);
  const second = render(<NoteEditor {...props} target={{ kind: "edit", note: latest }} />);
  expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("Unfinished explanation");
  await user.click(screen.getByRole("button", { name: "Save mine as the new version" }));
  await waitFor(() => expect(apply).toHaveBeenCalledWith(expect.objectContaining({ expected_note_revision: latest.revision, markdown: "Unfinished explanation" })));
  second.unmount();
  render(<NoteEditor {...props} target={{ kind: "edit", note: latest }} />);
  expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).value).toBe("A newer saved version");
});

it("prevents writing from being silently replaced while a save is in flight", async () => {
  const fake = new FakeServer();
  vi.stubGlobal("fetch", fake.fetch);
  const workspace = fake.addWorkspace("Study");
  const created = fake.addNote(workspace.id, "my_note", "Saving", "Original");
  const note = await getNote(created.id);
  let finish!: (result: { id: string; note_revision: string; library_revision: string; href: string; notice: string }) => void;
  const apply = vi.fn(() => new Promise<Parameters<typeof finish>[0]>(resolve => { finish = resolve; }));
  render(<NoteEditor target={{ kind: "edit", note }} apply={apply} onSaved={vi.fn()} onCancel={vi.fn()} />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your note"), " with edits");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).disabled).toBe(true);
  expect((screen.getByLabelText("Title") as HTMLInputElement).disabled).toBe(true);
  finish({ id: note.id, note_revision: "new", library_revision: "tree", href: "", notice: "Saved" });
  await waitFor(() => expect((screen.getByLabelText("Your note") as HTMLTextAreaElement).disabled).toBe(false));
});
