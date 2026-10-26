// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { getDebriefHistoryPage, type DebriefSummary } from "../../../api/debrief";
import { DebriefHistory } from "../DebriefHistory";
vi.mock("../../../api/debrief",()=>({getDebriefHistoryPage:vi.fn(),getDebrief:vi.fn()}));
afterEach(()=>{cleanup();vi.resetAllMocks();});
const item=(id:string)=>({id,local_date:"2026-09-01",covers_date:"2026-08-31",origin:"schedule",state:"ready",went_well:0,noticed:1,tasks:0,first_line:id} as DebriefSummary);
it("fetches older server pages deliberately and keeps the existing records",async()=>{
 vi.mocked(getDebriefHistoryPage).mockResolvedValueOnce({items:[item("first")],next_before:"cursor-1"}).mockResolvedValueOnce({items:[item("older")],next_before:null});
 render(<DebriefHistory/>);await screen.findByText("first");expect(getDebriefHistoryPage).toHaveBeenCalledTimes(1);
 await userEvent.click(screen.getByRole("button",{name:"Load older debriefs"}));await screen.findByText("older");expect(screen.getByText("first")).toBeTruthy();
 expect(getDebriefHistoryPage).toHaveBeenLastCalledWith("cursor-1",expect.any(AbortSignal));
 expect(screen.queryByRole("button",{name:"Load older debriefs"})).toBeNull();
});
it("retains loaded history on page failure and retries the same cursor",async()=>{
 vi.mocked(getDebriefHistoryPage).mockResolvedValueOnce({items:[item("kept")],next_before:"cursor-2"}).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce({items:[item("recovered")],next_before:null});
 render(<DebriefHistory/>);await screen.findByText("kept");await userEvent.click(screen.getByRole("button",{name:"Load older debriefs"}));
 await screen.findByRole("button",{name:"Retry debrief history"});expect(screen.getByText("kept")).toBeTruthy();
 await userEvent.click(screen.getByRole("button",{name:"Retry debrief history"}));await screen.findByText("recovered");
 await waitFor(()=>expect(getDebriefHistoryPage).toHaveBeenCalledTimes(3));expect(getDebriefHistoryPage).toHaveBeenLastCalledWith("cursor-2",expect.any(AbortSignal));
});
