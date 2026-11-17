// @vitest-environment jsdom
import { act, cleanup, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { renderApp } from '../../../testing';
import { appearanceStore } from '../../../theme/appearance';
afterEach(()=>{cleanup();localStorage.clear();appearanceStore.reset();vi.unstubAllGlobals();});
it('keeps the Rooms sidebar expanded when selecting or interacting with its destination',async()=>{
 const user=userEvent.setup();renderApp('/today');const more=await screen.findByRole('button',{name:'More'});
 await user.click(more);await user.click(screen.getByRole('link',{name:'Interview'}));await screen.findByRole('heading',{name:'Interview'});
 expect(more.getAttribute('aria-expanded')).toBe('true');expect(screen.getByRole('link',{name:'Interview'}).getAttribute('aria-current')).toBe('page');
 await user.click(screen.getByRole('heading',{name:'Interview'}));await user.keyboard('{Escape}');expect(more.getAttribute('aria-expanded')).toBe('true');
});
it.each(['desk','companion'] as const)('%s closes its popup on navigation, outside clicks and Escape',async(style)=>{
 const user=userEvent.setup();renderApp('/today');const more=await screen.findByRole('button',{name:'More'});act(()=>appearanceStore.setStyle(style));
 expect(screen.queryByRole('link',{name:'Interview'})).toBeNull();
 await user.click(more);await user.click(screen.getByRole('link',{name:'Interview'}));await screen.findByRole('heading',{name:'Interview'});expect(more.getAttribute('aria-expanded')).toBe('false');
 await user.click(more);await user.click(screen.getByRole('heading',{name:'Interview'}));expect(more.getAttribute('aria-expanded')).toBe('false');
 await user.click(more);await user.keyboard('{Escape}');expect(document.activeElement).toBe(more);expect(more.getAttribute('aria-expanded')).toBe('false');
});
it('reveals the active destination in a Rooms sidebar on a direct link',async()=>{
 renderApp('/library');const more=await screen.findByRole('button',{name:'More'});expect(more.getAttribute('aria-expanded')).toBe('true');expect(screen.getByRole('link',{name:'Library'}).getAttribute('aria-current')).toBe('page');
});
