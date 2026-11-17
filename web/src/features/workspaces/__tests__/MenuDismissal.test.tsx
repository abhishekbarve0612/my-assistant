// @vitest-environment jsdom
import { cleanup, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { renderApp } from '../../../testing';
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it('hides closed More links and closes after navigation and outside clicks',async()=>{
 const user=userEvent.setup();renderApp('/today');const more=await screen.findByRole('button',{name:'More'});
 expect(screen.queryByRole('link',{name:'Interview'})).toBeNull();
 await user.click(more);await user.click(screen.getByRole('link',{name:'Interview'}));await screen.findByRole('heading',{name:'Interview'});expect(more.getAttribute('aria-expanded')).toBe('false');
 await user.click(more);await user.click(screen.getByRole('heading',{name:'Interview'}));expect(more.getAttribute('aria-expanded')).toBe('false');
 await user.click(more);await user.keyboard('{Escape}');expect(document.activeElement).toBe(more);expect(more.getAttribute('aria-expanded')).toBe('false');
});
