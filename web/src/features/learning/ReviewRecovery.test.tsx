// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {ActivityPanel} from './ActivityPanel';
import type {Activity,StuckEpisode} from '../../api/learningActivities';
import {StuckPanel} from './StuckPanel';
afterEach(()=>{cleanup();window.localStorage.clear();vi.unstubAllGlobals();});
const base: Activity={id:'review',workspace_id:'w',kind:'teach_back',prompt:'Preparing task',state:'preparing',revision:1,hints:[],hints_remaining:0,feedback:null,attempt_id:null};
it('generated ordering task retains empty preparing draft',()=>{
 const view=render(<ActivityPanel run={base} onChange={vi.fn()}/>);
 view.rerender(<ActivityPanel run={{...base,kind:'order',state:'ready',prompt:'Order steps',items:[{id:'a',text:'First'},{id:'b',text:'Second'}]}} onChange={vi.fn()}/>);
 expect(screen.queryAllByRole('listitem')).toHaveLength(2);
 expect(screen.getByRole('button',{name:'Save answer'})).toBeTruthy();
});
it('a definitive partial-diagram rejection leaves all answer fields locked',async()=>{
 const user=userEvent.setup();
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({code:'invalid',message:'Label every requested diagram node.'},{status:400})));
 render(<ActivityPanel run={{...base,state:'ready',kind:'complete_diagram',nodes:[{id:'a',text:'A'},{id:'b',text:'B'}],edges:[]}} onChange={vi.fn()}/>);
 await user.type(screen.getByLabelText('A'),'server');
 await user.click(screen.getByRole('button',{name:'Save answer'}));
 await screen.findByText('Label every requested diagram node.');
 expect(screen.getByLabelText('B').closest('fieldset')!.disabled).toBe(false);
 expect((screen.getByLabelText('A') as HTMLInputElement).value).toBe('server');
 expect(screen.queryByRole('button',{name:'Reload activity'})).toBeNull();
 expect(screen.getByRole('button',{name:'Save answer'})).toBeTruthy();
});
it('stale stuck choice remains locked even after server state refresh',async()=>{
 const user=userEvent.setup();
 const episode: StuckEpisode={reason:'',reason_confirmed:0,needs_alternative:false,return_step:null,id:'episode',state:'active',revision:1,message:'I am stuck',prompt:'Choose',interventions:['clarify'],intervention:null};
 vi.stubGlobal('fetch',vi.fn(async()=>Response.json({code:'stale_revision',message:'This help session changed; reload it.'},{status:409})));
 const view=render(<StuckPanel threadId='t' episode={episode} onChange={vi.fn()}/>);
 await user.click(screen.getByRole('button',{name:'Clarify one word or step'}));
 await screen.findByText('This help session changed; reload it.');
 view.rerender(<StuckPanel threadId='t' episode={{...episode,revision:2,intervention:'clarify'}} onChange={vi.fn()}/>);
 expect((screen.getByRole('button',{name:'That helped'}) as HTMLButtonElement).disabled).toBe(false);
 expect(screen.queryByRole('button',{name:'Retry saved choice'})).toBeNull();
});
