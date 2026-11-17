import { useConversationLayout } from '../workspaces/ConversationLayout';
import { useOwnerTime } from '../today/useLocalDate';
import { Button } from '../../ui/Button';
import { LetterComposer } from './LetterComposer';
import './letters.css';
import { Link } from '../../router';
import { Icon } from '../../ui/Icon';
export function WriteView(){const {focused,setFocused}=useConversationLayout();const clock=useOwnerTime();return <section className="write-page"><nav className="room-entry-links write-entry-links" aria-label="Letters"><Link to="/inbox#letters"><Icon name="inbox" size={18} />Read letters</Link><Link to="/letters/correspondents">Who writes to you</Link></nav><div className="letters-heading"><p className="muted">{clock.timezone?new Intl.DateTimeFormat(undefined,{timeZone:clock.timezone,weekday:'long',day:'numeric',month:'long'}).format(clock.now):'Write'}</p><Button onClick={()=>setFocused(!focused)}>{focused?'Exit Focus':'Focus'}</Button></div><h1 className="sr-only">Write a letter</h1><LetterComposer/></section>}
