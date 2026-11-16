import { request } from './client';
export interface LetterDraft {slot:string;body:string;revision:number;updated_at:string|null}
export interface Proposal {id:string;kind:string;title:string;body:string;minutes:number|null;due:string;items:{title:string;minutes:number}[];state:string;result:{action_ids?:string[];brief?:string;workspace_id?:string;thread_id?:string;mode?:string;experiment_id?:string}|null}
export interface LetterMessage {id:string;seq:number;author:'owner'|'assistant';body:string;signature:string|null;wording:'model'|'care'|'demo'|'follow_up'|null;model:string|null;signal:string|null;voice?:string|null;created_at:string;reading: {about:string;underneath:string;needs:string[];asked_for:string;patterns:{text?:string;refs:string[]}[];not_shown:string;why:string}|null;proposals:Proposal[]}
export interface Letter {id:string;subject:string;state:'ongoing'|'wrapped';private:boolean;correspondent:string|null;reply_state:'idle'|'writing'|'held'|'failed';reply_error:unknown;hold_until:string|null;unread:boolean;read_seq:number;excerpt:string;last_message_at:string;messages:LetterMessage[];commitments?:Commitment[]}
export interface LetterPage {items:Letter[];next:string|null}
const enc=encodeURIComponent;
export const letterWrite=<T,>(method:'POST'|'PUT'|'PATCH',path:string,body:object={})=>request<T>(method,path,body,undefined,{replay:false});
export const getLetter=(id:string,signal?:AbortSignal)=>request<Letter>('GET',`/letters/${enc(id)}`,undefined,signal);
export const getLetterDraft=(slot:string)=>request<LetterDraft>('GET',`/letters/draft?slot=${enc(slot)}`);
export const saveLetterDraft=(slot:string,body:string,base_revision:number)=>letterWrite<LetterDraft>('PUT','/letters/draft',{slot,body,base_revision});
export const listLetters=(view:string,before?:string,signal?:AbortSignal)=>request<LetterPage>('GET',`/letters?view=${enc(view)}&limit=20${before?`&before=${enc(before)}`:''}`,undefined,signal);
export const letterUnread=()=>request<{count:number}>('GET','/letters/unread-count');
export const sendLetter=(body:string,request_id:string,draft_revision:number,letterId?:string)=>letterWrite<Letter>('POST',letterId?`/letters/${enc(letterId)}/replies`:'/letters',{body,request_id,draft_revision});
export const letterAction=<T=Letter,>(id:string,action:string,body:object={})=>letterWrite<T>('POST',`/letters/${enc(id)}/${action}`,body);
export const patchLetter=(id:string,body:object)=>letterWrite<Letter>('PATCH',`/letters/${enc(id)}`,body);
export const LETTERS_CHANGED='assistant:letters-changed';
export const lettersChanged=()=>window.dispatchEvent(new Event(LETTERS_CHANGED));
export interface Commitment {action_id:string;letter_id:string;title:string;due_at:string|null;accepted_at:string;outcome:'done'|'partly'|'skipped'|null;words:string;checked_at:string|null;follow_up_message_id:string|null;correspondent:string|null;subject:string|null}
export interface LetterSettings {follow_ups:boolean;telegram:boolean}
export const listCommitments=()=>request<{items:Commitment[]}>('GET','/letters/commitments');
export const checkInCommitment=(actionId:string,body:{outcome:'done'|'partly'|'skipped';words:string;request_id:string})=>letterWrite<Commitment>('POST',`/letters/commitments/${enc(actionId)}/check-in`,body);
export const getLetterSettings=()=>request<LetterSettings>('GET','/letters/settings');
export const putLetterSettings=(body:Partial<LetterSettings>)=>letterWrite<LetterSettings>('PUT','/letters/settings',body);
export interface Correspondent {id:string;signature:string;style:string;notices:string;state:'active'|'resting';letters:number;voice:string|null;signals:Record<string,number>;created_at:string;last_used_at:string}
export const listCorrespondents=()=>request<{items:Correspondent[]}>('GET','/letters/correspondents');
export const getCorrespondent=(id:string)=>request<Correspondent&{letters_list:Letter[]}>('GET',`/letters/correspondents/${enc(id)}`);
export const setCorrespondentVoice=(id:string,voice:string|null)=>letterWrite<Correspondent>('PATCH',`/letters/correspondents/${enc(id)}`,{voice});
