// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { LetterCheckInsToday } from '../LetterCheckInsToday';
import { LetterView } from '../LetterView';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const commitment={action_id:'a1',letter_id:'l1',title:'Solve one easy problem',due_at:'2026-11-16T15:30:00.000000+00:00',accepted_at:'2026-11-15T10:00:00.000000+00:00',outcome:null,words:'',checked_at:null,follow_up_message_id:null,correspondent:'the old teacher',subject:'An off day'};
it('shows due steps on Today and records a check-in with his words once',async()=>{
 const posts:Record<string,unknown>[]=[];
 vi.stubGlobal('fetch',vi.fn(async(url:string,o?:RequestInit)=>{
  if(o?.method==='POST'){const body=JSON.parse(String(o.body));posts.push({url,...body});return new Response(JSON.stringify({...commitment,outcome:body.outcome,words:body.words}));}
  return new Response(JSON.stringify({items:[commitment]}));
 }));
 const user=userEvent.setup();render(<LetterCheckInsToday/>);
 await screen.findByText('How did it go?');
 expect(screen.getByRole('link',{name:'a letter from the old teacher'}).getAttribute('href')).toBe('/letters/l1');
 await user.type(screen.getByLabelText('In your words (optional)'),'Seven minutes');
 await user.click(screen.getByRole('button',{name:'Partly'}));
 await screen.findByText('“Seven minutes”');
 expect(posts).toHaveLength(1);
 expect(posts[0]).toMatchObject({outcome:'partly',words:'Seven minutes'});
 expect(String(posts[0].url)).toContain('/letters/commitments/a1/check-in');
});
it('stays out of the way when nothing is due',async()=>{
 const fetch=vi.fn(async()=>new Response(JSON.stringify({items:[]})));vi.stubGlobal('fetch',fetch);
 const view=render(<LetterCheckInsToday/>);await waitFor(()=>expect(fetch).toHaveBeenCalled());
 expect(view.container.textContent).toBe('');
});
const msg={seq:2,author:'assistant',signature:'the old teacher',correspondent_id:'c',model:null,signal:null,created_at:'2026-11-16T05:00:00Z',reading:null};
const letter={id:'l1',subject:'An off day',state:'ongoing',private:false,correspondent:'the old teacher',reply_state:'idle',reply_error:null,hold_until:null,unread:false,read_seq:3,excerpt:'',last_message_at:'2026-11-16T05:00:00Z',
 messages:[
  {...msg,id:'m1',body:'Small is the point.',wording:'model',proposals:[
   {id:'p1',message_id:'m1',kind:'study_session',title:'Spring bean scopes',body:'It came up twice.',items:[],minutes:null,due:'none',state:'open',result:null},
   {id:'p2',message_id:'m1',kind:'experiment',title:'One problem after tea',body:'After morning tea',items:[],minutes:null,due:'none',state:'open',result:null}]},
  {...msg,id:'m2',seq:3,body:'A quick one about it. How did it go?',wording:'follow_up',proposals:[]}],
 commitments:[{...commitment,follow_up_message_id:'m2'}]};
it('shows the follow-up note with its check-in and the new P.S. actions',async()=>{
 const posts:{url:string;body:Record<string,unknown>}[]=[];
 vi.stubGlobal('fetch',vi.fn(async(url:string,o?:RequestInit)=>{
  if(o?.method==='POST'){posts.push({url,body:JSON.parse(String(o.body??'{}'))});return new Response(JSON.stringify({}));}
  if(url.includes('/workspaces'))return new Response(JSON.stringify({items:[]}));
  if(url.includes('/letters/draft'))return new Response(JSON.stringify({slot:'reply:l1',body:'',revision:0,updated_at:null}));
  return new Response(JSON.stringify(letter));
 }));
 const user=userEvent.setup();render(<LetterView id="l1"/>);
 await screen.findByText('a short check-in note from your assistant');
 // The follow-up note has no "how it landed" buttons; the model reply does.
 expect(screen.getAllByRole('group',{name:'How it landed'})).toHaveLength(1);
 expect(screen.getAllByRole('button',{name:"Didn't happen"}).length).toBeGreaterThan(0);
 const propose=screen.getByRole('button',{name:'Propose in Me'}) as HTMLButtonElement;
 expect(propose.disabled).toBe(true);
 await user.type(screen.getByLabelText('A smaller version for hard days'),'Just read it');
 await user.click(propose);
 await user.selectOptions(screen.getByLabelText('How'),'drill');
 await user.click(screen.getByRole('button',{name:'Start the session'}));
 await waitFor(()=>expect(posts.filter(p=>p.url.includes('/use'))).toHaveLength(2));
 const [exp,study]=posts.filter(p=>p.url.includes('/use'));
 expect(exp.body).toMatchObject({cue:'After morning tea',action:'One problem after tea',smaller:'Just read it'});
 expect(study.body).toMatchObject({mode:'drill'});
});
