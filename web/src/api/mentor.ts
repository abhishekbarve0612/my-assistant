import { request, newRequestId, listWorkspaces, listThreads, listSources, getLibrary } from './client';
import type { PersonalSpace, PersonalGoal, Practice, Suggestion, Reflection, RoutineItem, ReminderPreferences, MemoryRecord, MemorySettings, ExportJob } from './mentorTypes';
const mutation = <T>(method: 'POST'|'PATCH', path: string, body: object = {}, requestId = newRequestId()) => request<T>(method, path, {...body, request_id: requestId});
export const openPersonalSpace = (id?: string) => mutation<PersonalSpace>('POST','/me/space',{},id);
export const personalGoals = (workspace: string) => request<{items: PersonalGoal[]}>('GET',`/workspaces/${workspace}/goals`).then(r=>r.items);
export const addPersonalGoal = (workspace: string, title: string, id: string) => mutation<PersonalGoal>('POST',`/workspaces/${workspace}/goals`,{title,personal:true},id);
export const changePersonalGoal = (goal: PersonalGoal,state:string) => mutation<PersonalGoal>('POST',`/goals/${goal.id}/transitions`,{state,expected_revision:goal.revision});
export const practices = () => request<{items: Practice[]}>('GET','/me/practices').then(r=>r.items);
export const addPractice = (data: Omit<Practice,'id'|'state'>,id:string) => mutation<Practice>('POST','/me/practices',data,id);
export const changePractice = (practice:Practice) => mutation<Practice>('POST',`/me/practices/${practice.id}/${practice.state === 'active' ? 'pause' : 'resume'}`);
export const suggestions = (id?:string) => mutation<{items:Suggestion[]}>('POST','/me/suggestions',{},id).then(r=>r.items);
export const decideSuggestion = (id:string,decision:'accept'|'done'|'skip') => mutation<Suggestion>('POST',`/me/suggestions/${id}/${decision}`);
export const personalSignal = (kind:'tired'|'pain'|'illness'|'stop') => mutation('POST','/me/signals',{kind});
export const reflections = () => request<{items:Reflection[]}>('GET','/reflections').then(r=>r.items);
export const addReflection = (message:string,next_step:string,id:string) => mutation<Reflection>('POST','/reflections',{message,next_step:next_step || null},id);
export const routineItems = () => request<{items:RoutineItem[]}>('GET','/routine-items').then(r=>r.items);
export const configureRoutine = (item:RoutineItem,enabled:boolean,schedule = item.schedule) => mutation<RoutineItem>('POST','/routine-items',{kind:item.kind,enabled,schedule});
export const reminderPreferences = () => request<ReminderPreferences>('GET','/reminders/settings');
export const saveReminderPreferences = (data:ReminderPreferences,id:string) => mutation<ReminderPreferences>('PATCH','/reminders/settings',data,id);
export const memoryRecords = () => request<{items:MemoryRecord[]}>('GET','/memory').then(r=>r.items);
export const memoryPreferences = () => request<MemorySettings>('GET','/memory-settings');
export const saveMemoryPreferences = (data:Partial<MemorySettings>) => mutation<MemorySettings>('PATCH','/memory-settings',data);
export const editMemory = (record:MemoryRecord,text:string,id:string) => mutation<MemoryRecord>('PATCH',`/memory/${record.id}`,{text,expected_revision:record.revision},id);
export const forgetMemory = (id:string,requestId:string) => request('DELETE',`/memory/${id}?request_id=${encodeURIComponent(requestId)}`);
export const createExport = (id:string) => mutation<ExportJob>('POST','/exports',{},id);
export const exportStatus = (id:string) => request<ExportJob>('GET',`/jobs/${id}`);
export const deleteRecord = (kind:string,id:string,requestId:string) => mutation('POST','/deletions',{target_kind:kind,target_id:id},requestId);
export async function deletionTargets(kind:string,onPartial?:(message:string)=>void):Promise<{id:string;title:string}[]> {
  if(kind==='reflection') return (await reflections()).map(r=>({id:r.id,title:r.summary.slice(0,100)}));
  const spaces=await listWorkspaces();
  let personal:{space:null|{workspace_id:string;threads:import('./contracts').Thread[]}}={space:null};
  if(kind==='workspace'||kind==='thread') {
    try { personal=await request<typeof personal>('GET','/me/space'); }
    catch { onPartial?.('Personal records could not be listed. The choices below cover learning workspaces only. Refresh records to retry.'); }
  }
  if(kind==='workspace')return [...spaces,...(personal.space?[{id:personal.space.workspace_id,title:'Me (personal)'}]:[])];
  const grouped=await Promise.all(spaces.map(async space=>{
    if(kind==='thread')return (await listThreads(space.id)).map(t=>({id:t.id,title:`${space.title} / ${t.title}`}));
    if(kind==='source')return (await listSources(space.id)).map(t=>({id:t.id,title:`${space.title} / ${t.name}`}));
    const tree=await getLibrary(space.id);
    const flatten=(nodes:typeof tree.nodes):{id:string;title:string}[]=>nodes.flatMap(n=>[...(n.kind==='folder'?[]:[{id:n.id,title:`${space.title} / ${n.title}`}]),...flatten(n.children??[])]);
    return flatten(tree.nodes);
  }));
  return [...grouped.flat(),...(kind==='thread'&&personal.space?personal.space.threads.map(t=>({id:t.id,title:`Me / ${t.title}`})):[])];
}
export const addPersonalTodo = (title:string,due_local:string|null,id:string) => mutation<import('./contracts').Action>('POST','/me/todos',{title,due_local},id);
