import { describe, expect, it } from "vitest";
import { Segmenter, downsample, encodeWav, looksComplete } from "../segmenter";

const RATE = 16_000;
const FRAME = 320; // 20 ms
const tone = (level: number) => { const f = new Float32Array(FRAME); for (let i = 0; i < FRAME; i++) f[i] = (i % 2 ? -1 : 1) * level; return f; };
const feed = (s: Segmenter, level: number, ms: number) => Array.from({ length: ms / 20 }, () => s.push(tone(level))).flat();

describe("Segmenter", () => {
  it("finds a turn, keeps the first syllable, and ends it after the pause", () => {
    const s = new Segmenter({ sampleRate: RATE, pauseMs: 1000 });
    expect(feed(s, 0.002, 1000)).toEqual([]);
    const started = feed(s, 0.2, 600);
    expect(started).toEqual([{ type: "start" }]);
    const quiet = feed(s, 0.002, 1000);
    expect(quiet).toHaveLength(1);
    const end = quiet[0] as { type: "end"; audio: Float32Array; speechMs: number };
    expect(end.type).toBe("end");
    expect(end.speechMs).toBeGreaterThanOrEqual(580);
    // The pre-roll, the speech and the pause are all in the clip.
    expect(end.audio.length).toBeGreaterThan(RATE * 1.8);
  });

  it("drops a click that is too short to be a turn", () => {
    const s = new Segmenter({ sampleRate: RATE, pauseMs: 400 });
    feed(s, 0.002, 400);
    expect(feed(s, 0.3, 160)).toEqual([{ type: "start" }]);
    expect(feed(s, 0.002, 400)).toEqual([{ type: "discard" }]);
  });

  it("learns a noisy room so steady noise is not speech", () => {
    const s = new Segmenter({ sampleRate: RATE, pauseMs: 400 });
    expect(feed(s, 0.01, 3000)).toEqual([]);
    expect(feed(s, 0.015, 1000)).toEqual([]);
    expect(feed(s, 0.2, 300)).toEqual([{ type: "start" }]);
  });

  it("only interrupts a reply for sustained, louder speech", () => {
    const s = new Segmenter({ sampleRate: RATE, pauseMs: 400 });
    feed(s, 0.002, 400);
    s.mode = "barge";
    expect(feed(s, 0.02, 1000)).toEqual([]);
    expect(feed(s, 0.3, 200)).toEqual([]);
    expect(feed(s, 0.3, 200)).toEqual([{ type: "barge" }]);
    s.mode = "mute";
    expect(feed(s, 0.5, 1000)).toEqual([]);
  });

  it("can be ended early and previews the audio so far", () => {
    const s = new Segmenter({ sampleRate: RATE, pauseMs: 2000 });
    feed(s, 0.002, 200);
    feed(s, 0.2, 800);
    expect(s.snapshot()!.length).toBeGreaterThan(RATE * 0.8);
    expect(s.flush()?.type).toBe("end");
    expect(s.hearing).toBe(false);
  });
});

describe("audio helpers", () => {
  it("downsamples by averaging", () => {
    expect(Array.from(downsample(new Float32Array([1, 1, 1, 0, 0, 0]), 48_000))).toEqual([1, 0]);
  });
  it("writes a 16-bit mono WAV", async () => {
    const wav = encodeWav(new Float32Array([0, 1, -1]), 16_000);
    expect(wav.type).toBe("audio/wav");
    expect(wav.size).toBe(50);
  });
});

describe("looksComplete", () => {
  it("ends a turn on a finished sentence but not on a word that leads on", () => {
    expect(looksComplete("Explain how a B tree splits a page.")).toBe(true);
    expect(looksComplete("What is the difference between a mutex and a semaphore?")).toBe(true);
    expect(looksComplete("I think it is because.")).toBe(false);
    expect(looksComplete("So the cache sits in front of the database and")).toBe(false);
    expect(looksComplete("Okay so,")).toBe(false);
    expect(looksComplete("Yes.")).toBe(false);
    expect(looksComplete("Let me think...")).toBe(false);
    expect(looksComplete("Haan bhai samajh gaya matlab.")).toBe(false);
  });
});

describe("silence", () => {
  it("counts the quiet in the turn being heard", () => {
    const seg = new Segmenter({ sampleRate: 16_000, pauseMs: 1400 });
    const loud = new Float32Array(1600).fill(0.2), quiet = new Float32Array(1600);
    for (let i = 0; i < 4; i++) seg.push(loud);
    expect(seg.hearing).toBe(true);
    expect(seg.silence).toBe(0);
    for (let i = 0; i < 6; i++) seg.push(quiet);
    expect(seg.silence).toBeCloseTo(600);
    seg.push(loud);
    expect(seg.silence).toBe(0);
  });
});
