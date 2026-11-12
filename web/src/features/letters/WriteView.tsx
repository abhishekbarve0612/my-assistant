import { useConversationLayout } from '../workspaces/ConversationLayout';
import { useOwnerTime } from '../today/useLocalDate';
import { Button } from '../../ui/Button';
import { LetterComposer } from './LetterComposer';
import './letters.css';
export function WriteView(){const {focused,setFocused}=useConversationLayout();const clock=useOwnerTime();return <section className="write-page"><div className="letters-heading"><p className="muted">{clock.timezone?new Intl.DateTimeFormat(undefined,{timeZone:clock.timezone,weekday:'long',day:'numeric',month:'long'}).format(clock.now):'Write'}</p><Button onClick={()=>setFocused(!focused)}>{focused?'Exit Focus':'Focus'}</Button></div><h1 className="sr-only">Write a letter</h1><LetterComposer/></section>}
