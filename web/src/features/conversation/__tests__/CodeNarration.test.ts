// @vitest-environment jsdom
import { expect, it } from "vitest";
import { parseReplyMarkdown } from "../replyMarkdown";
import { speechText } from "../speechText";
import { nextPiece } from "../../voice/speakAsWritten";

const note = (summary: string) => `<!-- assistant-code-speech: ${JSON.stringify({ summary })} -->`;
const legacy = "A code example is shown on screen.";
const first = `${note("This configuration creates the service with its two dependencies.")}\n\`\`\`java\nreturn new AdminService(depA, depB);\n\`\`\``;
const second = `${note("This query selects only the active records.")}\n\`\`\`sql\nSELECT * FROM records WHERE active = 1;\n\`\`\``;

function allPieces(markdown: string) {
  let offset = 0;
  const clips: string[] = [];
  for (let attempt = 0; offset < markdown.length && attempt < 100; attempt++) {
    const piece = nextPiece(markdown, offset, true, true);
    expect(piece.next).toBeGreaterThan(offset);
    offset = piece.next;
    if (piece.speech) clips.push(piece.speech);
  }
  expect(offset).toBe(markdown.length);
  return clips.join(" ").replace(/\s+/g, " ").trim();
}

it("speaks each code explanation in its place, without code or hidden metadata", () => {
  const markdown = `Before.\n\n${first}\n\nBetween.\n\n${second}\n\nAfter.`;
  const expected = "Before. This configuration creates the service with its two dependencies. Between. This query selects only the active records. After.";
  expect(speechText(markdown).replace(/\s+/g, " ")).toBe(expected);
  expect(allPieces(markdown)).toBe(expected);
});

it("waits through a streamed narration record and its open code without losing the explanation", () => {
  const partial = 'Before.\n<!-- assistant-code-speech: {"summary":"This configuration creates';
  const firstPiece = nextPiece(partial, 0, false, true);
  expect(firstPiece.speech).toBe("Before.");
  expect(nextPiece(partial, firstPiece.next, false, true)).toEqual({ speech: "", next: firstPiece.next });
  const open = `Before.\n${note("This configuration creates the service.")}\n\`\`\`java\nreturn new AdminService();`;
  expect(nextPiece(open, firstPiece.next, false, true)).toEqual({ speech: "", next: firstPiece.next });
  const closed = `${open}\n\`\`\`\nAfter.`;
  expect(allPieces(closed)).toBe("Before. This configuration creates the service. After.");
});

it("uses only a neutral transition for legacy code and ignores malformed or unattached records", () => {
  expect(speechText("```java\nrun();\n``` ")).toBe(legacy);
  expect(speechText(`${note("Do not attach this.")}\n\nOrdinary prose.\n\n\`\`\`java\nrun();\n\`\`\``)).toBe(`Ordinary prose.\n\n${legacy}`);
  for (const marker of [
    '<!-- assistant-code-speech: {"summary": false} -->',
    '<!-- assistant-code-speech: {"summary": "unterminated',
    note("x".repeat(601)),
    note("return new AdminService();"),
  ]) {
    const markdown = `${marker}\n\`\`\`java\nrun();\n\`\`\`\nAfter.`;
    expect(speechText(markdown).replace(/\s+/g, " ")).toBe(`${legacy} After.`);
    expect(allPieces(markdown)).toBe(`${legacy} After.`);
  }
});

it("does not let an unterminated note swallow a later example or steal its summary", () => {
  const markdown = `<!-- assistant-code-speech: {"summary":"unfinished\n\`\`\`java\nrun();\n\`\`\`\n\n${second}`;
  const expected = `${legacy} This query selects only the active records.`;
  expect(speechText(markdown).replace(/\s+/g, " ")).toBe(expected);
  expect(allPieces(markdown)).toBe(expected);
});

it("hides malformed multiline narration while retaining the following code and prose", () => {
  const markdown = 'Before.\n<!-- assistant-code-speech:\n{"summary":"Hidden explanation"}\n```java\nrun();\n```\nAfter.';
  const expected = `Before. ${legacy} After.`;
  expect(speechText(markdown).replace(/\s+/g, " ")).toBe(expected);
  expect(allPieces(markdown)).toBe(expected);
});

it("does not create streaming fences from code-like text inside a hidden comment", () => {
  const markdown = "Before.\n<!-- old example:\n```java\nsecret();\n-->\nAfter.";
  expect(speechText(markdown).replace(/\s+/g, " ")).toBe("Before. After.");
  expect(allPieces(markdown)).toBe("Before. After.");
});

it("treats reserved-marker text inside code as literal code, never as narration", () => {
  const markdown = `\`\`\`html\n${note("Do not speak this marker from inside code.")}\n\`\`\``;
  expect(speechText(markdown)).toBe(legacy);
  expect(allPieces(markdown)).toBe(legacy);
});

it("skips the recovered unfenced Java sketch in both speech paths, preserving surrounding prose", () => {
  const markdown = "Before.\n- Example sketch:\n  - @Configuration\n    public class AppConfig {\n        @Bean\n        public AdminService adminService() { return new AdminService(); }\n    }\n\nAfter.";
  const expected = `Before. Example sketch: ${legacy} After.`;
  expect(speechText(markdown).replace(/\s+/g, " ")).toBe(expected);
  expect(allPieces(markdown)).toBe(expected);
  const open = markdown.slice(0, markdown.indexOf("    }"));
  const piece = nextPiece(open, 0, false);
  expect(piece.speech).not.toMatch(/Configuration|public|AdminService|Bean/);
});

it("preserves literal HTML comments inside recovered Java code", () => {
  const markdown = '- @Configuration\n  public class Example {\n      String html = "<!-- keep source -->";\n  }';
  const parsed = parseReplyMarkdown(markdown);
  expect(parsed.hidden).toHaveLength(0);
  expect(JSON.stringify(parsed.tokens)).toContain("<!-- keep source -->");
  expect(speechText(markdown)).toBe(legacy);
  expect(allPieces(markdown)).toBe(legacy);
});
