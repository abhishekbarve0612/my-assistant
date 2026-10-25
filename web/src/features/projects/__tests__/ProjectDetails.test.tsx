// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ProjectModuleBrowser } from "../ProjectModuleBrowser";
import { ProjectSessionView } from "../ProjectSessionView";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const module = { id: "bazaar.payments", title: "Payments", summary: "Payment strategies", scope: ["payments/"], reads_from: [], reading: ["payments/Payment.java"], shows: ["Adapter"], left_out: ["Retries"] };
it("opens original code only on request and keeps source text inert", async () => {
  const reads: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => { const url=String(input); reads.push(url); if(url.includes("/file?")) return Response.json({path:module.reading[0],text:"class Payment {}\n<script>bad()</script>"}); if(url.includes("/map")) return Response.json({text:"# Payment flow\nCalls the provider adapter."}); if(url.includes("/drafts"))return Response.json({items:[]});return Response.json({id:"bazaar",modules:[module]}); });
  render(<ProjectModuleBrowser projectId="bazaar" workspaceId="w1" onStart={()=>{}} locked={false} onTasksChanged={()=>{}}/>);
  await userEvent.click(await screen.findByText("Payments",{selector:"summary"}));
  expect(reads.some(p=>p.includes("/file?"))).toBe(false);
  await userEvent.click(screen.getByRole("button",{name:"Read payments/Payment.java"}));
  await screen.findByText("class Payment {}");
  expect(screen.getByText("<script>bad()</script>")).toBeTruthy(); expect(document.querySelector("script")).toBeNull();
});
it("writes a task only after explicit submission and shows no-model recovery", async () => {
  const writes: unknown[]=[];
  vi.stubGlobal("fetch",async(input:RequestInfo|URL,init?:RequestInit)=>{const url=String(input);if(init?.method==="POST"){writes.push(JSON.parse(String(init.body)));return Response.json({id:"d1",workspace_id:"w1",module_id:module.id,task_id:"t1",ask:"Adapters",state:"no_model",problem:null,original_is_answer:true,task:null});}if(url.includes("/drafts"))return Response.json({items:[]});return Response.json({id:"bazaar",modules:[module]});});
  render(<ProjectModuleBrowser projectId="bazaar" workspaceId="w1" onStart={()=>{}} locked={false} onTasksChanged={()=>{}}/>);
  await userEvent.click(await screen.findByText("Payments",{selector:"summary"}));
  await userEvent.type(screen.getByLabelText("What would you like to practise?"),"Adapters");expect(writes).toHaveLength(0);
  await userEvent.click(screen.getByRole("button",{name:"Write me a task"}));
  await screen.findByText(/needs a model/i);expect(writes[0]).toMatchObject({workspace_id:"w1",module_id:module.id,ask:"Adapters",request_id:expect.any(String)});
});
it("stops a session only after confirmation and reconciles a lost response by reading",async()=>{
 let state="active";let posts=0;const session=()=>({id:"s1",workspace_id:"w1",task_id:"t1",written_by:"catalogue",project_id:"bazaar",module_id:module.id,kind:"build",title:"Payment task",folder:"/tmp/practice",state,thread_id:"t1",link_id:"l1",workshop:{id:"ws1",state:"active",steps:[]},scope:["payments/"],reading:[],stale:false,created_at:"2026-10-25T00:00:00Z",ended_at:null});
 vi.stubGlobal("fetch",async(input:RequestInfo|URL,init?:RequestInit)=>{if(init?.method==="POST"){posts++;state="ended";throw new TypeError("lost");}if(String(input).includes("/workshops/"))return Response.json({code:"not_found",message:"No workshop"},{status:404});return Response.json(session());});
 render(<ProjectSessionView id="s1"/>);await userEvent.click(await screen.findByRole("button",{name:"Stop this task"}));expect(posts).toBe(0);const dialog=screen.getByRole("dialog");await userEvent.click(within(dialog).getByRole("button",{name:"Stop task"}));await screen.findByText(/couldn't confirm/i);await userEvent.click(screen.getByRole("button",{name:"Check saved task status"}));await waitFor(()=>expect(screen.queryByRole("button",{name:"Stop this task"})).toBeNull());expect(posts).toBe(1);
});
