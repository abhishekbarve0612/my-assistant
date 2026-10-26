// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { renderApp } from "../../../testing";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("names a readiness read failure and retries without starting an interview", async () => {
 const { fake } = renderApp("/today", {}, f => { f.failNext("GET /interview/readiness", {status:503,message:"Readiness temporarily unavailable"}); });
 await screen.findByText("Readiness temporarily unavailable");
 await userEvent.click(screen.getByRole("button",{name:"Retry interview readiness"}));
 await waitFor(()=>expect(screen.queryByText("Readiness temporarily unavailable")).toBeNull());
 expect(fake.requests("GET","/interview/readiness")).toHaveLength(2);
 expect(fake.requests("POST","/interview/")).toHaveLength(0);
});
