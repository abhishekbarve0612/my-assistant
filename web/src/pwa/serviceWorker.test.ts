// Runs public/sw.js against a stand-in for the service worker globals (node environment).
import { beforeEach, describe, expect, it } from "vitest";
import source from "../../public/sw.js?raw";
import manifestText from "../../public/manifest.webmanifest?raw";

const iconFiles = Object.keys(import.meta.glob("../../public/icons/*.png"));
const ORIGIN = "https://my-mac.tail1234.ts.net";

type Handler = (event: unknown) => void;

function loadWorker(network: (request: Request) => Promise<Response>) {
  const handlers: Record<string, Handler> = {};
  const store = new Map<string, Response>();
  const keyOf = (key: Request | string) => (typeof key === "string" ? new URL(key, ORIGIN).href : key.url);
  const cache = {
    put: async (key: Request | string, response: Response) => void store.set(keyOf(key), response),
    match: async (key: Request | string) => store.get(keyOf(key))?.clone(),
  };
  const shown: { title: string; options: NotificationOptions }[] = [];
  const windows: { url: string; navigated?: string; focus: () => Promise<unknown>; navigate: (url: string) => Promise<unknown> }[] = [];
  const opened: string[] = [];
  const self = {
    location: new URL(ORIGIN),
    addEventListener: (type: string, handler: Handler) => (handlers[type] = handler),
    skipWaiting: () => undefined,
    registration: { showNotification: async (title: string, options: NotificationOptions) => void shown.push({ title, options }) },
    clients: {
      claim: async () => undefined,
      matchAll: async () => windows,
      openWindow: async (url: string) => void opened.push(url),
    },
  };
  const caches = { open: async () => cache, keys: async () => [], delete: async () => true };
  new Function("self", "caches", "fetch", source)(self, caches, network);

  /** Dispatches a fetch event; resolves to the worker's response, or null when it stays out. */
  async function request(path: string, init: { method?: string; mode?: RequestMode } = {}) {
    const req = new Request(new URL(path, ORIGIN), { method: init.method ?? "GET" });
    if (init.mode) Object.defineProperty(req, "mode", { value: init.mode });
    let answered = null as Promise<Response> | null;
    handlers.fetch({ request: req, respondWith: (r: Promise<Response>) => (answered = r) });
    return answered;
  }
  /** Dispatches an event that uses waitUntil, and waits for its work. */
  async function dispatch(type: string, event: object) {
    let work: Promise<unknown> = Promise.resolve();
    handlers[type]({ ...event, waitUntil: (p: Promise<unknown>) => (work = p) });
    await work;
  }
  const push = (data: unknown) =>
    dispatch("push", { data: { json: () => (typeof data === "string" ? JSON.parse(data) : data) } });
  const click = (url: unknown) => {
    const notification = { data: { url }, closed: false, close() { this.closed = true; } };
    return dispatch("notificationclick", { notification }).then(() => notification);
  };
  return { request, store, push, click, shown, windows, opened };
}

// A same-origin response, as the browser would type it.
const ok = (body: string) => async () =>
  Object.defineProperty(new Response(body, { status: 200 }), "type", { value: "basic" });
const offline = async (): Promise<Response> => {
  throw new TypeError("offline");
};

describe("service worker", () => {
  let online = true;
  let worker: ReturnType<typeof loadWorker>;
  beforeEach(() => {
    online = true;
    worker = loadWorker((req) => (online ? ok(`fresh ${new URL(req.url).pathname}`)() : offline()));
  });

  it("never answers or stores API requests", async () => {
    expect(await worker.request("/api/v1/companion/today")).toBeNull();
    expect(await worker.request("/api")).toBeNull();
    expect(await worker.request("/api/v1/actions/a1/transitions", { method: "POST" })).toBeNull();
    expect([...worker.store.keys()].some((key) => key.includes("/api"))).toBe(false);
  });

  it("serves the shell from the network and keeps it for offline", async () => {
    const page = await worker.request("/library/notes/n1", { mode: "navigate" });
    expect(await page!.text()).toBe("fresh /library/notes/n1");
    await worker.request("/assets/index-abc.js");
    online = false;
    const again = await worker.request("/today", { mode: "navigate" });
    expect(await again!.text()).toBe("fresh /library/notes/n1"); // the one cached page
    expect(await (await worker.request("/assets/index-abc.js"))!.text()).toBe("fresh /assets/index-abc.js");
  });

  it("shows an offline notice when nothing is cached yet", async () => {
    online = false;
    const page = await worker.request("/today", { mode: "navigate" });
    expect(await page!.text()).toContain("You're offline");
  });
});

describe("service worker notifications", () => {
  let worker: ReturnType<typeof loadWorker>;
  beforeEach(() => {
    worker = loadWorker(offline);
  });

  it("shows a pushed message with its tag and page", async () => {
    await worker.push({ title: "Read chapter 3", body: "Due now.", url: "/today", tag: "reminder-r1" });
    expect(worker.shown).toHaveLength(1);
    expect(worker.shown[0].title).toBe("Read chapter 3");
    expect(worker.shown[0].options).toMatchObject({ body: "Due now.", tag: "reminder-r1", data: { url: "/today" } });
  });

  it("falls back to a plain message for an unreadable push", async () => {
    await worker.push("not json");
    expect(worker.shown[0].title).toBe("Assistant");
    expect(worker.shown[0].options.data).toEqual({ url: "/today" });
  });

  it("opens only same-origin pages", async () => {
    await worker.push({ title: "x", url: "https://evil.example/" });
    await worker.push({ title: "y", url: "//evil.example/" });
    expect(worker.shown.map((n) => n.options.data)).toEqual([{ url: "/today" }, { url: "/today" }]);
  });

  it("opens the app at the message's page, reusing an open window", async () => {
    const closed = await worker.click("/me");
    expect(closed.closed).toBe(true);
    expect(worker.opened).toEqual([`${ORIGIN}/me`]);

    const open = { url: `${ORIGIN}/library`, focus: async () => open, navigate: async (url: string) => { open.navigated = url; } } as (typeof worker.windows)[number];
    worker.windows.push(open);
    await worker.click("/today");
    expect(open.navigated).toBe(`${ORIGIN}/today`);
    expect(worker.opened).toHaveLength(1);
  });
});

describe("web app manifest", () => {
  const manifest = JSON.parse(manifestText);

  it("is installable: standalone, in scope, with 192, 512 and maskable icons", () => {
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url.startsWith(manifest.scope)).toBe(true);
    const icons = manifest.icons as { src: string; sizes: string; purpose: string }[];
    expect(icons.map((i) => i.sizes)).toEqual(expect.arrayContaining(["192x192", "512x512"]));
    expect(icons.some((i) => i.purpose === "maskable")).toBe(true);
    for (const icon of icons) expect(iconFiles).toContain(`../../public${icon.src}`);
  });
});
