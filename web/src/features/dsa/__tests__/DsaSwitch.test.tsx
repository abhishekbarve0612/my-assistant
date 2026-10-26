// @vitest-environment jsdom
import { cleanup, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { DsaSession } from "../../../api/dsa";
import { renderApp } from "../../../testing";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function setup(){return renderApp("/",{},fake=>{
 const w=fake.addWorkspace("Algorithms"); const problem=fake.dsa.addProblem();const q=fake.interview.addQuestion(problem.label);
 fake.interview.route("POST","/interview/sessions",new URLSearchParams(),{workspace_id:w.id,kind:"dsa",level:"basic",mode:"interviewer",hint_policy:"none",timebox_minutes:25,question_ids:[q.id],request_id:"seed-interview"});
 const interview=fake.interview.sessions[0];
 fake.dsa.sessions.push({id:"switch-dsa",workspace_id:w.id,thread_id:interview.thread_id,problem,mode:"interview",style:"real",guidance:"ask_first",pen_paper:false,language:"java",state:"active",step:null,steps:[],events:[],cases:[],flags:[],brief_state:"no_model",brief:null,recap_state:"none",recap:null,interview_session_id:interview.id,created_at:fake.now(),ended_at:null,controls:{coordinated_tutoring:true}} as DsaSession);
 return `/workspaces/${w.id}/threads/${interview.thread_id}`;
});}
it("switches only after confirmation and preserves the same unsent chat editor",async()=>{
 const {fake}=setup();const user=userEvent.setup();
 const composer=await screen.findByRole("textbox",{name:"Message"});await user.type(composer,"Keep my question about the approach");
 await user.click(await screen.findByRole("button",{name:"Switch to tutoring"}));
 expect(fake.requests("POST","/interview/sessions/").filter(r=>r.path.endsWith("/switch"))).toHaveLength(0);
 await user.click(screen.getByRole("button",{name:"Stop interview and continue tutoring"}));
 await screen.findByText("Step 1 of 11 · Read");
 expect(screen.getByRole("textbox",{name:"Message"})).toBe(composer);
 expect((composer as HTMLTextAreaElement).value).toBe("Keep my question about the approach");
 await waitFor(()=>expect((composer as HTMLTextAreaElement).disabled).toBe(false));
 expect(fake.dsa.sessions[0].mode).toBe("tutor");
 expect(fake.requests("POST","/threads/")).toHaveLength(0);
});
it("reconciles a lost switch response without repeating the transition",async()=>{
 const {fake}=setup();await screen.findByRole("button",{name:"Switch to tutoring"});const original=globalThis.fetch;
 vi.stubGlobal("fetch",async(url:RequestInfo|URL,init?:RequestInit)=>{const response=await original(url,init);if(String(url).endsWith("/switch")&&init?.method==="POST")throw new TypeError("Lost switch response");return response;});
 await userEvent.click(screen.getByRole("button",{name:"Switch to tutoring"}));
 await userEvent.click(screen.getByRole("button",{name:"Stop interview and continue tutoring"}));
 await screen.findByText("Step 1 of 11 · Read");
 expect(fake.requests("POST","/interview/sessions/").filter(r=>r.path.endsWith("/switch"))).toHaveLength(1);
 expect(fake.dsa.sessions[0].events.filter(e=>e.data.transition==="interview_to_tutor")).toHaveLength(1);
});
