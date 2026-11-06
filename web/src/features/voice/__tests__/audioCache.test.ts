import { expect, it, vi } from "vitest";
import { AudioClipCache } from "../audioCache";

it("reuses completed clips, expires after idle time, and evicts least recently used bytes", async () => {
  let now = 0;
  const cache = new AudioClipCache(10, 6, () => now);
  const make = vi.fn(async () => new Blob(["abc"]));
  const get = (key: string) => cache.get(key, make, new AbortController().signal);
  await get("a"); await get("b"); now = 1; await get("a"); await get("c");
  expect(make).toHaveBeenCalledTimes(3);
  await get("b"); expect(make).toHaveBeenCalledTimes(4);
  now = 12; await get("b"); expect(make).toHaveBeenCalledTimes(5);
});
it("shares pending synthesis without letting one listener cancel another", async () => {
  const cache = new AudioClipCache();
  let finish!: (blob: Blob) => void;
  const make = vi.fn(() => new Promise<Blob>(resolve => { finish = resolve; }));
  const a = new AbortController(); const b = new AbortController();
  const first = cache.get("same", make, a.signal).catch(error => error.name);
  const second = cache.get("same", make, b.signal);
  await Promise.resolve(); a.abort(); finish(new Blob(["audio"]));
  expect(await first).toBe("AbortError"); expect((await second).size).toBe(5);
  expect(make).toHaveBeenCalledTimes(1);
});
it("serializes requests and never caches cancelled or failed audio", async () => {
  const cache = new AudioClipCache(); const a = new AbortController();
  let finish!: (blob: Blob) => void;
  const make = vi.fn(() => new Promise<Blob>(resolve => { finish = resolve; }));
  const first = cache.get("a", make, a.signal).catch(error => error.name);
  await Promise.resolve();
  const next = vi.fn(async () => new Blob(["second"]));
  const second = cache.get("b", next, new AbortController().signal);
  expect(next).not.toHaveBeenCalled(); a.abort(); finish(new Blob(["cancelled"]));
  expect(await first).toBe("AbortError"); await second;
  await cache.get("a", next, new AbortController().signal);
  expect(next).toHaveBeenCalledTimes(2);
});
it("clears pending and completed private clips", async () => {
  const cache = new AudioClipCache(); const make = vi.fn(async () => new Blob(["audio"]));
  await cache.get("a", make, new AbortController().signal); cache.clear();
  await cache.get("a", make, new AbortController().signal);
  expect(make).toHaveBeenCalledTimes(2);
});
