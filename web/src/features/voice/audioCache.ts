/** Private, tab-local audio. Only completed clips count toward the byte limit. */
const cancelled = () => new DOMException("Reading stopped", "AbortError");
interface Pending { controller: AbortController; listeners: number; promise: Promise<Blob> }
export class AudioClipCache {
  private clips = new Map<string, { blob: Blob; used: number }>();
  private pending = new Map<string, Pending>();
  private tail: Promise<unknown> = Promise.resolve();
  constructor(private ttl = 600_000, private maxBytes = 50 * 1024 * 1024, private now = Date.now) {}
  clear() {
    this.clips.clear();
    for (const task of this.pending.values()) task.controller.abort();
    this.pending.clear();
  }
  private prune() {
    let bytes = 0;
    for (const [key, entry] of this.clips) {
      if (this.now() - entry.used >= this.ttl) this.clips.delete(key);
      else bytes += entry.blob.size;
    }
    for (const [key, entry] of this.clips) {
      if (bytes <= this.maxBytes) break;
      bytes -= entry.blob.size; this.clips.delete(key);
    }
  }
  get(key: string, make: (signal: AbortSignal) => Promise<Blob>, signal: AbortSignal): Promise<Blob> {
    if (signal.aborted) return Promise.reject(cancelled());
    this.prune();
    const cached = this.clips.get(key);
    if (cached) {
      cached.used = this.now(); this.clips.delete(key); this.clips.set(key, cached);
      return Promise.resolve(cached.blob);
    }
    let task = this.pending.get(key);
    if (!task || task.controller.signal.aborted) {
      const controller = new AbortController();
      const created: Pending = { controller, listeners: 0, promise: Promise.resolve(null as unknown as Blob) };
      created.promise = this.tail.then(async () => {
        if (controller.signal.aborted) throw cancelled();
        const blob = await make(controller.signal);
        if (controller.signal.aborted) throw cancelled();
        if (blob.size && blob.size <= this.maxBytes) {
          this.clips.set(key, { blob, used: this.now() }); this.prune();
        }
        return blob;
      }).finally(() => { if (this.pending.get(key) === created) this.pending.delete(key); });
      this.tail = created.promise.catch(() => undefined);
      this.pending.set(key, created); task = created;
    }
    const owned = task;
    owned.listeners++;
    return new Promise<Blob>((resolve, reject) => {
      let settled = false;
      const finish = () => {
        if (settled) return false;
        settled = true; signal.removeEventListener("abort", abort);
        if (--owned.listeners === 0 && this.pending.get(key) === owned) owned.controller.abort();
        return true;
      };
      const abort = () => { if (finish()) reject(cancelled()); };
      signal.addEventListener("abort", abort, { once: true });
      owned.promise.then(blob => { if (finish()) resolve(blob); }, error => { if (finish()) reject(error); });
    });
  }
}
export const speechAudioCache = new AudioClipCache();
if (typeof window !== "undefined") {
  window.addEventListener("assistant:unauthenticated", () => speechAudioCache.clear());
  window.addEventListener("assistant:audio-clear", () => speechAudioCache.clear());
}
