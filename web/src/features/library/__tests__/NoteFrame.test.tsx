// @vitest-environment jsdom
import { cleanup, screen, fireEvent } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { renderApp } from '../../../testing';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it('keeps exact-version sandboxed reading recoverable without claiming that load verified the response', async () => {
 let revision = '';
 renderApp('/', {}, fake => { const w = fake.addWorkspace('Reading'); const n = fake.addNote(w.id, 'study_guide', 'Guide to trees', 'Trees'); revision = n.revisions[0].id; return `/library/notes/${n.id}?revision=${revision}`; });
 const frame = await screen.findByTitle('Guide to trees');
 expect(frame.getAttribute('sandbox')).toBe(''); expect(frame.getAttribute('src')).toContain(`/revisions/${revision}/view`);
 expect(screen.getByText('Loading the stored document…')).toBeTruthy();
 fireEvent.load(frame); expect(screen.queryByText('Loading the stored document…')).toBeNull();
 fireEvent.error(frame); expect(screen.getByText(/could not be loaded in this reader/i)).toBeTruthy();
 expect(screen.getByRole('link', { name: 'Open stored version' }).getAttribute('href')).toContain(`/revisions/${revision}/view`);
 fireEvent.click(screen.getByRole('button', { name: 'Retry document' }));
 expect(screen.getByText('Loading the stored document…')).toBeTruthy();
 fireEvent.click(screen.getByRole('button', { name: 'Compact reading' }));
 expect(screen.getByRole('button', { name: 'Compact reading' }).getAttribute('aria-pressed')).toBe('true');
 expect(screen.getByRole('heading', { name: 'Guide to trees' })).toBeTruthy();
 expect(screen.getByTitle('Guide to trees').getAttribute('sandbox')).toBe('');
});
