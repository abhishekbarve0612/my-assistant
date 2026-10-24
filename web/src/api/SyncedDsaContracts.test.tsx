// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import recorded from "./__fixtures__/dsa-contract.json";
import { getDsaProblem, getDsaSession, type DsaProblem } from "./dsa";
import { ProblemDetails } from "../features/dsa/ProblemDetails";
import { getMessages } from "./client";
import { fromMessage } from "../features/conversation/useTurns";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("reads and renders the real server's string operation counts without exposing pattern hints", async () => {
  vi.stubGlobal("fetch", async () => Response.json(recorded.opened.problem));
  const problem = await getDsaProblem(recorded.opened.problem.id);
  render(<ProblemDetails problem={problem} />);
  expect(screen.getByText(/aim for O\(n log n\)/)).toBeTruthy();
  expect(screen.getByText(/10\^10 steps/)).toBeTruthy();
  expect(screen.queryByText(recorded.opened.problem.tags[0])).toBeNull();
  expect(typeof problem.budget.too_slow_steps).toBe("string");
});

it("honors server-filtered real interview flags and reveals the ended timeline", async () => {
  const responses = [recorded.real_active, recorded.real_ended];
  vi.stubGlobal("fetch", async () => Response.json(responses.shift()));
  const active = await getDsaSession(recorded.real_active.id);
  const ended = await getDsaSession(recorded.real_active.id);
  expect(active.flags).toEqual([]);
  expect(active.events.some((e) => e.kind === "flag")).toBe(false);
  expect(ended.flags[0].category).toBe("reasoning_gap");
  expect(ended.state).toBe("ended");
  expect(ended.recap_state).toBe("pending");
});

it("records that summaries omit full problem content and history omits workspace identity", () => {
  expect(recorded.problems.items[0]).not.toHaveProperty("statement");
  expect(recorded.log_while_active.items[0]).not.toHaveProperty("workspace_id");
  expect(recorded.log_while_active.items[0].flags).toBe(1);
  expect((recorded.opened.problem as DsaProblem).origin).toBe("leetcode");
});

it("does not invent ordinals when the real message route omits them", async () => {
  vi.stubGlobal("fetch", async () => Response.json(recorded.messages));
  const messages = await getMessages(recorded.tutor.thread_id);
  expect(messages.items.length).toBeGreaterThan(0);
  expect(messages.items[0]).not.toHaveProperty("ordinal");
  expect(fromMessage(messages.items[0]).ordinal).toBeNull();
});
