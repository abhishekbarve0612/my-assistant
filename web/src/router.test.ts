import { describe, expect, it } from "vitest";
import { parseRoute } from "./router";

describe("route recovery", () => {
  it("opens the dedicated notes workspace directly", () => {
    expect(parseRoute("/notes")).toEqual({ area: "notes" });
  });
  it("opens Study Coach directly", () => {
    expect(parseRoute("/study-coach")).toEqual({ area: "study_coach" });
  });
  it("turns broken URL encoding into the missing-page view", () => {
    expect(parseRoute("/workspaces/%broken/threads/t1")).toEqual({ area: "missing" });
    expect(parseRoute("/library/notes/%E0%A4%A")).toEqual({ area: "missing" });
  });

  it("keeps correctly encoded identities intact", () => {
    expect(parseRoute("/workspaces/Java%20notes/threads/t1")).toEqual({ area: "workspace", workspaceId: "Java notes", view: "conversation", threadId: "t1" });
  });
});
