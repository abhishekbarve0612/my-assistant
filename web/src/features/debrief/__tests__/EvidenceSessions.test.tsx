// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { EvidenceEntry } from "../../../api/debrief";
import { listDebriefEvidence } from "../../../api/debrief";
import { getDsaSession, listDsaLog } from "../../../api/dsa";
import { getInterview, listInterviews } from "../../../api/client";
import { DebriefEvidence } from "../DebriefEvidence";
vi.mock("../../../api/debrief", () => ({listDebriefEvidence: vi.fn()}));
vi.mock("../../../api/dsa", () => ({getDsaSession: vi.fn(), listDsaLog: vi.fn(async()=>[])}));
vi.mock("../../../api/client", () => ({getInterview: vi.fn(), listInterviews: vi.fn(async()=>[]), getInterviewFeedback: vi.fn()}));
afterEach(()=>{ cleanup(); vi.clearAllMocks(); });
function setup(kind:string) {
 const entry = {ref:{kind,id:"old-evidence"},session_id:"exact/session",workspace_id:"w/1",source:kind==="dsa_event"?"dsa":"interview",topic:"DSA",topic_key:"dsa",at:"2026-10-24",day:"2026-10-24",polarity:"mistake",categories:[],item:"p:1",label:"Stored feedback",quote:"my answer",note:""} as EvidenceEntry;
 vi.mocked(listDebriefEvidence).mockResolvedValue([entry]);
 render(<DebriefEvidence refs={[entry.ref]} text="Original feedback" onClose={()=>{}} />);
}
it("opens the exact DSA parent without scanning log history",async()=>{
 vi.mocked(getDsaSession).mockResolvedValue({id:"exact/session",workspace_id:"w/1",thread_id:"thread/1",events:[]} as never);
 setup("dsa_event");
 expect((await screen.findByRole("link",{name:"Open DSA recap"})).getAttribute("href")).toBe("/workspaces/w%2F1/threads/thread%2F1");
 expect(getDsaSession).toHaveBeenCalledWith("exact/session",expect.any(AbortSignal));
 expect(listDsaLog).not.toHaveBeenCalled();
});
it("opens the exact interview parent without scanning interview history",async()=>{
 vi.mocked(getInterview).mockResolvedValue({id:"exact/session",workspace_id:"w/1",state:"ended"} as never);
 setup("interview_score");
 expect((await screen.findByRole("link",{name:"Open interview feedback"})).getAttribute("href")).toBe("/interview/sessions/exact%2Fsession");
 expect(listInterviews).not.toHaveBeenCalled();
});
it("does not link a mismatched workspace or substitute another DSA session",async()=>{
 vi.mocked(getDsaSession).mockResolvedValue({id:"exact/session",workspace_id:"other",thread_id:"wrong",events:[]} as never);
 setup("dsa_event");
 await screen.findByText("Stored feedback");
 expect(screen.queryByRole("link",{name:"Open DSA recap"})).toBeNull();
 expect(listDsaLog).not.toHaveBeenCalled();
});
it("makes a failed exact lookup retryable without falling back to history scanning",async()=>{
 const user = (await import("@testing-library/user-event")).default.setup();
 vi.mocked(getInterview).mockRejectedValueOnce(new Error("network"));
 setup("interview_score");
 await screen.findByText("Couldn't check the cited session. The evidence above is still available.");
 vi.mocked(getInterview).mockResolvedValue({id:"exact/session",workspace_id:"w/1",state:"ended"} as never);
 await user.click(screen.getByRole("button",{name:"Retry cited session"}));
 await screen.findByRole("link",{name:"Open interview feedback"});
 expect(listInterviews).not.toHaveBeenCalled();
});
