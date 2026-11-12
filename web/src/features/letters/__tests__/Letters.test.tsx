// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import fixture from '../../../api/__fixtures__/letters-contract.json';
import { LetterComposer } from '../LetterComposer';
afterEach(()=>{cleanup();localStorage.clear();vi.unstubAllGlobals();});
it('sends once, retains newer words after a late acknowledgement, and does not send on Enter',async()=>{
 let finish!:(r:Response)=>void;
 const fetch=vi.fn(async(url:string,options?:RequestInit)=>{
  if(options?.method==='POST')return new Promise<Response>(r=>{finish=r});
  return new Response(JSON.stringify(url.includes('draft')?fixture.draft_empty:{}));
 });vi.stubGlobal('fetch',fetch);
 render(<LetterComposer />);const user=userEvent.setup();const box=await screen.findByLabelText('Your letter');
 await screen.findByText('Draft recovered');
 await user.type(box,'First{Enter}line');expect(fetch.mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(0);
 await user.click(screen.getByRole('button',{name:'Send'}));
 await user.clear(box);await user.type(box,'New thoughts');
 finish(new Response(JSON.stringify(fixture.send_writing)));
 await screen.findByRole('link',{name:'View letter'});expect((box as HTMLTextAreaElement).value).toBe('New thoughts');
 expect(fetch.mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(1);
});
it('recovers an uncertain send with the identical request identity after remount',async()=>{
 const sent:Record<string,unknown>[]=[];
 vi.stubGlobal('fetch',vi.fn(async(_url:string,o?:RequestInit)=>{
  if(o?.method==='POST'){sent.push(JSON.parse(String(o.body)));if(sent.length===1)throw Error('lost');return new Response(JSON.stringify(fixture.send_writing));}
  return new Response(JSON.stringify(fixture.draft_empty));
 }));const user=userEvent.setup();
 const view=render(<LetterComposer/>);const box=await screen.findByLabelText('Your letter');await user.type(box,'Keep this');await user.click(screen.getByRole('button',{name:'Send'}));await screen.findByRole('button',{name:'Check send'});
 view.unmount();render(<LetterComposer/>);await user.click(await screen.findByRole('button',{name:'Check send'}));await screen.findByRole('link',{name:'View letter'});
 expect(sent[0].request_id).toBe(sent[1].request_id);expect(sent[0].body).toBe(sent[1].body);
});
it('blocks Send until an in-flight draft checkpoint finishes',async()=>{
 let finish!:(r:Response)=>void;let saving=false;
 vi.stubGlobal('fetch',vi.fn(async(_url:string,o?:RequestInit)=>{if(o?.method==='PUT'){saving=true;return new Promise<Response>(r=>{finish=r})}return new Response(JSON.stringify(fixture.draft_empty));}));
 const user=userEvent.setup();render(<LetterComposer/>);await user.type(await screen.findByLabelText('Your letter'),'A draft');await waitFor(()=>expect(saving).toBe(true),{timeout:2000});expect((screen.getByRole('button',{name:'Send'})as HTMLButtonElement).disabled).toBe(true);
 finish(new Response(JSON.stringify({...fixture.draft_saved,body:'A draft'})));await waitFor(()=>expect((screen.getByRole('button',{name:'Send'})as HTMLButtonElement).disabled).toBe(false));
});
it('offers explicit checkpoint recovery without requiring another edit',async()=>{
 let fail=true;let puts=0;
 vi.stubGlobal('fetch',vi.fn(async(_url:string,o?:RequestInit)=>{if(o?.method==='PUT'){puts++;if(fail)throw Error('offline');return new Response(JSON.stringify({...fixture.draft_saved,body:'Recover me'}))}return new Response(JSON.stringify(fixture.draft_empty));}));
 const user=userEvent.setup();render(<LetterComposer/>);await user.type(await screen.findByLabelText('Your letter'),'Recover me');await screen.findByRole('button',{name:'Reconnect draft'}, {timeout:2500});fail=false;await user.click(screen.getByRole('button',{name:'Reconnect draft'}));await waitFor(()=>expect(puts).toBe(2),{timeout:2500});await screen.findByText('Saved');
});
