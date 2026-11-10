// @vitest-environment jsdom
import { expect, it } from "vitest";
import { codeParts } from "../codeHighlight";

it("highlights code without changing quotes, markup, whitespace or trailing newlines", () => {
  const source = '@Component\nclass Example {\n\tString value = "<img src=x>"; // inert\n  int count = 42;\n}\n\n';
  const parts = codeParts(source, "java");
  expect(parts.map(part => part.text).join("")).toBe(source);
  expect(parts.find(part => part.text === "class")?.kind).toBe("keyword");
  expect(parts.find(part => part.text === '"<img src=x>"')?.kind).toBe("string");
  expect(parts.find(part => part.text === "42")?.kind).toBe("number");
  expect(parts.find(part => part.text === "// inert")?.kind).toBe("comment");
});

it("uses each language's comment syntax and preserves unsupported languages", () => {
  expect(codeParts('print("# literal") # comment', "python").filter(part => part.kind === "comment").map(part => part.text)).toEqual(["# comment"]);
  expect(codeParts("SELECT 1; -- comment", "sql").find(part => part.text === "-- comment")?.kind).toBe("comment");
  expect(codeParts("raw <script>\n", "unknown")).toEqual([{ text: "raw <script>\n" }]);
});
