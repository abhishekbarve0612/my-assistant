import type { ReactNode } from 'react';
import { useAppearance } from '../theme/appearance';
import { CompanionFace } from './CompanionFace';
import { Icon, type IconName } from './Icon';
export type RoomName = 'today' | 'study' | 'write' | 'notes' | 'practice';
const icons: Record<RoomName, IconName> = { today: 'today', study: 'learning', write: 'pen', notes: 'notebook', practice: 'target' };
/** The same room identity in three deliberately different visual treatments. */
export function RoomHeading({ title, description, room, children }: { title: string; description: string; room: RoomName; children?: ReactNode }) {
  const { style } = useAppearance();
  return <header className={`room-heading room-link room-${room}`}>
    <span className="room-heading-visual" aria-hidden="true">{style === 'companion' ? <CompanionFace size={64} /> : <Icon name={icons[room]} size={30} />}</span>
    <div className="room-heading-copy"><h1>{title}</h1><p>{description}</p></div>
    {children && <div className="room-heading-actions">{children}</div>}
  </header>;
}
