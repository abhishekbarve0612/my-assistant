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

  it("holds an open code block and describes a closed one", () => {
    const open = "Here it is.\n```java\nlock.lock();";
    const first = nextPiece(open, 0, false);
    expect(first.speech).toBe("Here it is.");
    expect(nextPiece(open, first.next, false)).toEqual({ speech: "", next: first.next });
    const closed = open + "\n```\nThat's all.";
    expect(nextPiece(closed, first.next, true).speech).toBe("Code shown on screen.\nThat's all.");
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
