// @vitest-environment jsdom
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

function openReply(text: string, userText?: string) {
  return renderApp("/", {}, (fake) => {
    const { workspace, thread } = seedThread(fake);
    if (userText) fake.addMessage(thread.id, "user", userText);
    fake.addMessage(thread.id, "assistant", text, "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
}

it("renders a reply with readable headings, emphasis, lists, quotes and a comparison table", async () => {
  openReply("# Transaction isolation\n\nUse **repeatable read** with `SELECT`.\n\n- Read committed\n- Repeatable read\n\n> Check the database behavior.\n\n| Level | Reads |\n| --- | --- |\n| Serializable | Consistent |", "# Keep my input literal");
  const reply = await screen.findByRole("article", { name: "Tutor" });
  expect(within(reply).getByRole("heading", { name: "Transaction isolation", level: 3 })).toBeTruthy();
  expect(within(reply).getByText("repeatable read", { selector: "strong" })).toBeTruthy();
  expect(within(reply).getByText("SELECT", { selector: "code" })).toBeTruthy();
  expect(within(reply).getAllByRole("listitem")).toHaveLength(2);
  expect(within(reply).getByText("Check the database behavior.", { selector: "blockquote p" })).toBeTruthy();
  expect(within(reply).getByRole("columnheader", { name: "Level" })).toBeTruthy();
  expect(within(reply).getByRole("cell", { name: "Serializable" })).toBeTruthy();
  const owner = screen.getByRole("article", { name: "You" });
  expect(owner.textContent).toBe("# Keep my input literal");
  expect(within(owner).queryByRole("heading")).toBeNull();
});

it("copies the code itself without its Markdown fence and preserves whole-reply copying", async () => {
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  const markdown = "Run this example:\n\n```java\nSystem.out.println(\"<ready>&amp;\");\n```";
  openReply(markdown);
  await user.click(await screen.findByRole("button", { name: "Copy java code" }));
  expect(write).toHaveBeenLastCalledWith("System.out.println(\"<ready>&amp;\");");
  await screen.findByText("Code copied.");
  await user.click(screen.getByRole("button", { name: "Copy reply" }));
  expect(write).toHaveBeenLastCalledWith(markdown);
});

it("keeps code selectable and explains manual copying if clipboard access fails", async () => {
  const user = userEvent.setup();
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("Denied"));
  openReply("```sql\nSELECT id FROM projects;\n```");
  await user.click(await screen.findByRole("button", { name: "Copy sql code" }));
  await screen.findByText("Copy is unavailable here. Select the code and copy it.");
  const example = screen.getByRole("region", { name: "sql code" });
  expect(example.tabIndex).toBe(0);
  expect(example.textContent).toBe("SELECT id FROM projects;");
});

it("keeps streamed code visible but waits for the reply to settle before copying it", async () => {
  const user = userEvent.setup();
  const { fake } = renderApp("/", { replies: "manual" }, (fake) => {
    const { workspace, thread } = seedThread(fake);
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.type(await screen.findByLabelText("Message"), "Show Java");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(fake.lastTurn()?.listeners.size).toBe(1));
  const turn = fake.lastTurn()!;
  act(() => fake.emit(turn.id, "text_delta", { text: "```java\nclass Example {" }));
  const code = await screen.findByRole("region", { name: "java code" });
  expect(code.textContent).toBe("class Example {");
  expect((screen.getByRole("button", { name: "Copy java code" }) as HTMLButtonElement).disabled).toBe(true);
  act(() => fake.emit(turn.id, "completed", { message_id: "m-formatted", text: "```java\nclass Example {}\n```", cost: { status: "demo", microusd: 0 } }));
  await waitFor(() => expect(code.textContent).toBe("class Example {}"));
  expect((screen.getByRole("button", { name: "Copy java code" }) as HTMLButtonElement).disabled).toBe(false);
});

it("keeps reply HTML inert and rejects executable links while allowing ordinary web links", async () => {
  openReply('[Good reference](https://example.test/reference)\n\n[Bad link](java&#x73;cript:alert(1))\n\n<img src="x" onerror="alert(1)">\n\n<script>alert(1)</script>\n\n![Diagram](https://example.test/tracker.png)');
  const reply = await screen.findByRole("article", { name: "Tutor" });
  const reference = within(reply).getByRole("link", { name: "Good reference" });
  expect(reference.getAttribute("href")).toBe("https://example.test/reference");
  expect(reference.getAttribute("rel")).toContain("noreferrer");
  expect(within(reply).queryByRole("link", { name: "Bad link" })).toBeNull();
  expect(within(reply).getByText("Bad link")).toBeTruthy();
  expect(reply.querySelector("img,script,iframe")).toBeNull();
  expect(within(reply).getByRole("link", { name: "Open image: Diagram" }).getAttribute("href")).toBe("https://example.test/tracker.png");
});

it("opens in-app Markdown links through the router", async () => {
  const user = userEvent.setup();
  openReply("[Check spending](/settings#settings-spending)");
  await user.click(await screen.findByRole("link", { name: "Check spending" }));
  const spending = await screen.findByRole("heading", { name: "Spending", level: 2 });
  expect(window.location.hash).toBe("#settings-spending");
  await waitFor(() => expect(document.activeElement).toBe(spending));
});
