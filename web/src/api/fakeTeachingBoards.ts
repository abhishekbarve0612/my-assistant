import recorded from "./__fixtures__/companion-contract.json";
import type { FakeServer } from "./fake";
import type { TeachingBoardData, BoardAction } from "./teachingBoards";

export class FakeTeachingBoards {
  enabled = import.meta.env.VITE_COMPANION_PREVIEW === "1";
  boards: TeachingBoardData[] = [];
  constructor(private readonly fake: FakeServer) {}
  route(method: string, path: string, body: Record<string, unknown> | null): Response | undefined {
    if (!path.startsWith("/learning/boards")) return;
    const fail = (message: string, status = 422) => Response.json({ code: status === 409 ? "stale_revision" : "invalid", message }, { status });
    if (!this.enabled) return fail("Drawing is disabled.", 404);
    if (path === "/learning/boards") return this.fake.once(body, "board.create", body, 201, () => {
      const board = { ...structuredClone(recorded.boards[0]), id: this.fake.nextId("board"), workspace_id: String(body!.workspace_id), thread_id: String(body!.thread_id) } as TeachingBoardData;
      this.boards.push(board); return structuredClone(board);
    });
    const board = this.boards.find(b => b.id === decodeURIComponent(path.split("/")[3]));
    if (!board) return fail("That board isn't available.", 404);
    if (method === "GET") return Response.json(board);
    const replay = this.fake.replay(body, body, "board.act"); if (replay) return replay;
    if (body!.expected_revision !== board.revision) return fail("This board changed. Reload it.", 409);
    const action = body!.action as BoardAction;
    if (action.type === "label" && !board.nodes.some(n => n.id === action.node_id)) return fail("Choose a visible node.");
    if (action.type === "connect" && (!board.nodes.some(n => n.id === action.from_id) || !board.nodes.some(n => n.id === action.to_id))) return fail("Connect visible nodes.");
    return this.fake.once(body, "board.act", body, 200, () => {
      if (action.type === "next") { const next = recorded.boards[Math.min(board.step + 1, recorded.boards.length - 1)]; board.step = next.step; board.nodes = structuredClone(next.nodes); board.edges = structuredClone(next.edges); board.steps = structuredClone(next.steps); }
      if (action.type === "previous") board.step = Math.max(0, board.step - 1);
      if (action.type === "restart") board.step = 0;
      if (action.type === "label") board.marks.labels[action.node_id] = action.text;
      if (action.type === "connect") board.marks.connections.push({ from_id: action.from_id, to_id: action.to_id });
      if (action.type === "clear_marks") board.marks = { labels: {}, connections: [] };
      board.revision++; return structuredClone(board);
    });
  }
}
