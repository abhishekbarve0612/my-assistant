// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { liveCommand, nextPiece } from "../speakAsWritten";

describe("nextPiece", () => {
  it("waits for a finished sentence, then speaks it without markup", () => {
    expect(nextPiece("A **mutex** is a lo", 0, false)).toEqual({ speech: "", next: 0 });
    const first = nextPiece("A **mutex** is a lock. Only one", 0, false);
    expect(first.speech).toBe("A mutex is a lock.");
    const rest = nextPiece("A **mutex** is a lock. Only one thread holds it.", first.next, true);
    expect(rest.speech).toBe("Only one thread holds it.");
  });

  it("doesn't split numbers or list markers", () => {
    expect(nextPiece("It costs 3.5 ms per call", 0, false).speech).toBe("");
    const text = "Steps:\n1. Lock it.\n2. Use it.\n";
    const first = nextPiece(text, 0, false);
    expect(first.speech).toContain("Lock it.");
  });

  it("holds an open code block and uses a neutral transition for a legacy closed one", () => {
    const open = "Here it is.\n```java\nlock.lock();";
    const first = nextPiece(open, 0, false);
    expect(first.speech).toBe("Here it is.");
    expect(nextPiece(open, first.next, false)).toEqual({ speech: "", next: first.next });
    const closed = open + "\n```\nThat's all.";
    expect(nextPiece(closed, first.next, true).speech).toBe("A code example is shown on screen.\nThat's all.");
  });

  it("takes everything finished so far, up to a cap", () => {
    const long = "One. Two. Three. ";
    expect(nextPiece(long, 0, false).speech).toBe("One. Two. Three.");
    const many = Array.from({ length: 80 }, (_, i) => `Sentence number ${i} here.`).join(" ") + " ";
    const piece = nextPiece(many, 0, false);
    expect(piece.next).toBeLessThanOrEqual(620);
    expect(piece.next).toBeGreaterThan(400);
  });
});

describe("liveCommand", () => {
  it("knows the spoken commands, and only as the whole utterance", () => {
    expect(liveCommand("Stop listening.")).toBe("stop");
    expect(liveCommand("Okay, end voice mode")).toBe("stop");
    expect(liveCommand("Next question, please.")).toBe("next");
    expect(liveCommand("Can I get a hint?")).toBe("hint");
    expect(liveCommand("Pause the interview")).toBe("pause");
    expect(liveCommand("Could you repeat the question?")).toBe("repeat_question");
    expect(liveCommand("Say that again.")).toBe("repeat");
    expect(liveCommand("I would stop listening to the queue and use a hint of caching")).toBeNull();
  });
});


it.each(["~~~", "````"])("never advances inside %s fences across stream chunks", (fence) => {
  const initial = `Before.\n${fence}python\n# A comment.\nprint("secret");\n`;
  const first = nextPiece(initial, 0, false);
  expect(first.speech).toBe("Before.");
  expect(first.next).toBeLessThanOrEqual(initial.indexOf(fence));
  const full = initial + `${fence}\nAfter.`;
  const rest = nextPiece(full, first.next, true);
  expect(rest.speech).toBe("A code example is shown on screen.\nAfter.");
  expect(rest.next).toBe(full.length);
});


it("keeps shorter embedded fences inside a long fence silent and consumes code-only replies", () => {
  const open = "Before.\n````markdown\n```js\nconst value = 1; // Sentence.\n```\n";
  const first = nextPiece(open, 0, false);
  expect(first.speech).toBe("Before.");
  expect(nextPiece(open, first.next, false)).toEqual({ speech: "", next: first.next });
  const full = open + "````\nAfter.";
  expect(nextPiece(full, first.next, true).speech).toBe("A code example is shown on screen.\nAfter.");
  const code = "~~~python\nprint('silent')\n~~~\n";
  expect(nextPiece(code, 0, false)).toEqual({ speech: "A code example is shown on screen.", next: code.length });
  expect(nextPiece("~~~python\nprint('silent')", 0, true).speech).toBe("A code example is shown on screen.");
});

it.each(["```", "~~~", "````"].flatMap(fence => [
  { name: "quoted", prefix: "> ", opener: "> ", heading: "", fence },
  { name: "list nested", prefix: "    ", opener: "    ", heading: "1. Example:\n\n", fence },
  { name: "double quoted", prefix: "> > ", opener: "> > ", heading: "", fence },
  { name: "nested list", prefix: "     ", opener: "     ", heading: "1. Example:\n   - Inner:\n\n", fence },
  { name: "quote inside list", prefix: "  > ", opener: "- > ", heading: "", fence },
  { name: "quote list quote", prefix: ">   > ", opener: "> - > ", heading: "", fence },
]))("does not speak from inside $name $fence fences", ({ prefix, heading, fence, opener }) => {
  const start = `Before.\n${heading}${opener ?? prefix}${fence}python\n${prefix}# A comment.\n${prefix}print("secret");\n`;
  const first = nextPiece(start, 0, false);
  expect(first.next).toBeLessThanOrEqual(start.indexOf((opener ?? prefix) + fence));
  const full = start + `${prefix}${fence}\nAfter.`;
  const rest = nextPiece(full, first.next, true);
  expect([first.speech, rest.speech].join(" ")).toContain("After.");
  expect(rest.speech).not.toMatch(/secret|comment|python/);
});

it.each([
  "Before.\n> ```python\n> print('silent')\nAfter.",
  "Before.\n1. Example:\n\n    ```python\n    print('silent')\n\nAfter.",
])("retains prose after an unfinished fence leaves its Markdown container", (text) => {
  const piece = nextPiece(text, 0, true);
  expect(piece.speech).toContain("After.");
  expect(piece.speech).not.toContain("silent");
});


it("keeps unindented lazy list continuation inside an unfinished code fence silent", () => {
  const start = "1. Example:\n\n    ```python\n    # A comment.\nprint('secret');\n";
  const first = nextPiece(start, 0, false);
  expect(first.next).toBeLessThanOrEqual(start.indexOf("    ```"));
  expect(nextPiece(start, first.next, true).speech).not.toContain("secret");
});

it("can take just the first sentence and waits through common abbreviations", () => {
  expect(nextPiece("First sentence. Second sentence. ", 0, false, true).speech).toBe("First sentence.");
  expect(nextPiece("Dr. Smith uses 3.5 milliseconds. More", 0, false, true).speech).toBe("Dr. Smith uses 3.5 milliseconds.");
});
it("bounds punctuation-free prose without slicing an open code fence", () => {
  const text = "a long phrase ".repeat(600);
  const piece = nextPiece(text, 0, false, true);
  expect(piece.next).toBeGreaterThan(0); expect(piece.next).toBeLessThanOrEqual(600);
  expect(nextPiece("```\n" + text, 0, false, true).speech).toBe("");
});

it("recognizes a sentence's final punctuation without waiting for another token", () => {
  expect(nextPiece("First sentence.", 0, false, true).speech).toBe("First sentence.");
  expect(nextPiece("Dr.", 0, false, true).speech).toBe("");
});

it("keeps inline Markdown containers intact when selecting an early sentence", () => {
  const text = "**First sentence. Second sentence.** More text.";
  const first = nextPiece(text, 0, true, true);
  expect(first.speech).toBe("First sentence.");
  expect(nextPiece(text, first.next, true, true).speech).toBe("Second sentence. More text.");
  expect(nextPiece("**First sentence. ", 0, false, true).speech).toBe("");
});

it.each([
  "> **First sentence.\n> Second sentence.**",
  "[First sentence. Second sentence.][ref]\n\n[ref]: https://example.com",
])("does not leak nested or reference-link markup into sentence clips", text => {
  let offset = 0; const clips: string[] = [];
  while (offset < text.length) {
    const piece = nextPiece(text, offset, true, true);
    expect(piece.next).toBeGreaterThan(offset); offset = piece.next; clips.push(piece.speech);
  }
  expect(clips.join(" ").replace(/\s+/g, " ").trim()).toBe("First sentence. Second sentence.");
});
