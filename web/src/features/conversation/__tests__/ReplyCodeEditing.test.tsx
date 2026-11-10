// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ReplyContent } from "../ReplyContent";
import { renderApp, seedThread } from "../../../testing";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("edits inside the existing code box, copies edited text and resets to the original", async () => {
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  const { container } = render(<ReplyContent text={'```java\nclass Example { int count = 1; }\n```'} />);
  const box = container.querySelector(".reply-code");
  await user.click(screen.getByRole("button", { name: "Edit java code" }));
  const editor = screen.getByRole("textbox", { name: "java code editor" }) as HTMLTextAreaElement;
  expect(box?.contains(editor)).toBe(true);
  expect(editor.value).toBe("class Example { int count = 1; }");
  expect(document.activeElement).toBe(editor);
  expect(screen.getByText("Temporary edits. The saved reply stays unchanged.")).toBeTruthy();
  fireEvent.change(editor, { target: { value: 'class Example { String text = "<script>"; }' } });
  expect(box?.querySelector(".syntax-keyword")?.textContent).toBe("class");
  expect(box?.querySelector(".syntax-string")?.textContent).toBe('"<script>"');
  expect(box?.querySelector("script")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Copy edited java code" }));
  expect(write).toHaveBeenLastCalledWith('class Example { String text = "<script>"; }');
  await user.click(screen.getByRole("button", { name: "Done editing java code" }));
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.getByRole("region", { name: "java code" }).textContent).toBe('class Example { String text = "<script>"; }');
  await user.click(screen.getByRole("button", { name: "Reset original java code" }));
  expect(screen.getByRole("region", { name: "java code" }).textContent).toBe("class Example { int count = 1; }");
  await user.click(screen.getByRole("button", { name: "Copy java code" }));
  expect(write).toHaveBeenLastCalledWith("class Example { int count = 1; }");
});

it("keeps edits local to their code box and leaves whole-reply copying and saved history intact", async () => {
  const user = userEvent.setup();
  const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
  const markdown = "```python\nprint(1)\n```\n\n```sql\nSELECT 2;\n```";
  const { fake } = renderApp("/", {}, fake => {
    const { workspace, thread } = seedThread(fake);
    fake.addMessage(thread.id, "assistant", markdown, "tutor");
    return `/workspaces/${workspace.id}/threads/${thread.id}`;
  });
  await user.click(await screen.findByRole("button", { name: "Edit python code" }));
  fireEvent.change(screen.getByRole("textbox", { name: "python code editor" }), { target: { value: "print(3)" } });
  expect(screen.getByRole("region", { name: "sql code" }).textContent).toBe("SELECT 2;");
  await user.click(screen.getByRole("button", { name: "Copy reply" }));
  expect(write).toHaveBeenLastCalledWith(markdown);
  expect(fake.requests("PATCH", "")).toHaveLength(0);
  expect(fake.requests("PUT", "")).toHaveLength(0);
  cleanup();
  render(<ReplyContent text={markdown} />);
  expect(screen.getByRole("region", { name: "python code" }).textContent).toBe("print(1)");
});

it("disables editing while streaming and resets temporary edits when the source block changes", async () => {
  const user = userEvent.setup();
  const view = render(<ReplyContent streaming text={'```js\nconst count = 1;'} />);
  expect((screen.getByRole("button", { name: "Edit js code" }) as HTMLButtonElement).disabled).toBe(true);
  view.rerender(<ReplyContent text={'```js\nconst count = 1;\n```'} />);
  await user.click(screen.getByRole("button", { name: "Edit js code" }));
  fireEvent.change(screen.getByRole("textbox", { name: "js code editor" }), { target: { value: "const count = 9;" } });
  view.rerender(<ReplyContent text={'```js\nconst count = 2;\n```'} />);
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.getByRole("region", { name: "js code" }).textContent).toBe("const count = 2;");
  expect(screen.queryByRole("button", { name: "Copy edited js code" })).toBeNull();
});

it("keeps unsupported languages editable as literal text and clipboard errors recoverable", async () => {
  const user = userEvent.setup();
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("Denied"));
  render(<ReplyContent text={'```custom-language\noriginal\n```'} />);
  await user.click(screen.getByRole("button", { name: "Edit custom-language code" }));
  const editor = screen.getByRole("textbox", { name: "custom-language code editor" });
  fireEvent.change(editor, { target: { value: "<img src=x onerror=alert(1)>\n\n" } });
  await user.click(screen.getByRole("button", { name: "Copy edited custom-language code" }));
  await screen.findByText("Copy is unavailable here. Select the code and copy it.");
  expect((editor as HTMLTextAreaElement).value).toBe("<img src=x onerror=alert(1)>\n\n");
  expect(within(screen.getByRole("region", { name: "custom-language code" })).queryByRole("img")).toBeNull();
});

it("hides narration annotations while preserving editable blocks and literal markers inside code", async () => {
  const user = userEvent.setup();
  const marker = '<!-- assistant-code-speech: {"summary":"This configuration creates the service."} -->';
  const view = render(<ReplyContent text={`${marker}\n\n\`\`\`java\nclass Service {}\n\`\`\``} />);
  expect(view.container.textContent).not.toContain("This configuration creates the service.");
  expect(view.container.textContent).not.toContain("assistant-code-speech");
  await user.click(screen.getByRole("button", { name: "Edit java code" }));
  expect((screen.getByRole("textbox", { name: "java code editor" }) as HTMLTextAreaElement).value).toBe("class Service {}");
  view.rerender(<ReplyContent streaming text={'Intro.\n\n<!-- assistant-code-speech: {"summary":"Incomplete'} />);
  expect(view.container.textContent).toBe("Intro.");
  view.rerender(<ReplyContent text={`\`\`\`text\n${marker}\n\`\`\``} />);
  expect(screen.getByRole("region", { name: "text code" }).textContent).toBe(marker);
});
