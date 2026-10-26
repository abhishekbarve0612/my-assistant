import { afterEach, expect, it, vi } from "vitest";
import { listDebriefEvidence, type EvidenceEntry } from "../../../api/debrief";
afterEach(()=>vi.unstubAllGlobals());
const entry = {ref:{kind:"interview_score",id:"old-score"},session_id:"old-session",day:"2025-01-01",at:"2025-01-01T00:00:00Z",workspace_id:"w1",source:"interview",topic:"DSA",topic_key:"dsa",polarity:"mistake",categories:[],item:"q:1",label:"Old evidence",quote:"Stored answer",note:""} as EvidenceEntry;
it("loads an old exact reference directly and deduplicates repeated citations",async()=>{
 const fetcher=vi.fn(async(_url:RequestInfo|URL)=>Response.json(entry));vi.stubGlobal("fetch",fetcher);
 expect(await listDebriefEvidence(undefined,[entry.ref,entry.ref])).toEqual([entry]);
 expect(fetcher).toHaveBeenCalledTimes(1);expect(String(fetcher.mock.calls[0][0])).toContain("/evidence/interview_score/old-score");
});
it("falls back once when an older server lacks exact routes",async()=>{
 const fetcher=vi.fn(async(url:RequestInfo|URL)=>String(url).includes("?days=")?Response.json({items:[entry]}):Response.json({detail:"Not Found"},{status:404}));vi.stubGlobal("fetch",fetcher);
 expect(await listDebriefEvidence(undefined,[entry.ref,{kind:"review_mark",id:"absent"}])).toEqual([entry]);
 expect(fetcher.mock.calls.filter(([url])=>String(url).includes("?days=90"))).toHaveLength(1);
});
it("does not replace unavailable exact evidence with a recent record",async()=>{
 const fetcher=vi.fn(async()=>Response.json({code:"not_found",message:"The cited evidence is not available."},{status:404}));vi.stubGlobal("fetch",fetcher);
 expect(await listDebriefEvidence(undefined,[entry.ref])).toEqual([]);expect(fetcher).toHaveBeenCalledTimes(1);
});
it("keeps failed exact reads retryable instead of implying that evidence is absent",async()=>{
 vi.stubGlobal("fetch",vi.fn(async()=>Response.json({code:"offline",message:"Temporarily unavailable"},{status:503})));
 await expect(listDebriefEvidence(undefined,[entry.ref])).rejects.toMatchObject({code:"offline"});
});
