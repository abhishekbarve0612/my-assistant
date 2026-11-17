// @vitest-environment jsdom
import { cleanup, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it } from 'vitest';
import { renderApp } from '../../../testing';
afterEach(cleanup);
it('saves and clears the reply name only on explicit save', async () => {
 const user = userEvent.setup(); const { fake } = renderApp('/settings#settings-reply-name');
 const input = await screen.findByLabelText('Name used in replies');
 expect(input.getAttribute('maxlength')).toBe('40');
 await user.type(input, 'Ada'); expect(fake.requests('PATCH', '/settings')).toHaveLength(0);
 await user.click(screen.getByRole('button', {name:'Save name'}));
 await screen.findByText('Name saved.');
 expect((input as HTMLInputElement).value).toBe('Ada');
 await user.clear(input); await user.click(screen.getByRole('button', {name:'Save name'}));
 await screen.findByText('Name cleared.');
});
it('groups settings without removing section anchors or phone setup guidance', async () => {
 renderApp('/settings#settings-reply-name');
 await screen.findByRole('heading', {name:'Settings', level:1});
 for (const name of ['Replies & voice', 'Daily help', 'Advanced', 'Your data']) expect(screen.getByText(name, {selector:'summary'})).toBeTruthy();
 const nav = screen.getByRole('navigation', {name:'Settings sections'});
 expect(within(nav).getByRole('link', {name:'Phone setup'}).getAttribute('href')).toBe('#settings-phone-setup');
 await userEvent.click(within(nav).getByRole('link', {name:'Phone setup'}));
 expect(await screen.findByText(/Verified on this device:/)).toBeTruthy();
});
it('keeps a refused name draft and blocks another write after an uncertain save until reload', async () => {
 const user = userEvent.setup(); const { fake } = renderApp('/settings#settings-reply-name');
 const input = await screen.findByLabelText('Name used in replies');
 await user.type(input, 'Ada');
 fake.failNext('PATCH /settings', {status:422, code:'invalid_name', message:'Choose another name.'});
 await user.click(screen.getByRole('button',{name:'Save name'}));
 await screen.findByText('Choose another name.');
 expect((input as HTMLInputElement).value).toBe('Ada');
 expect((screen.getByRole('button',{name:'Save name'}) as HTMLButtonElement).disabled).toBe(false);
 fake.failNext('PATCH /settings', {status:503,code:'unavailable',message:'Unavailable'});
 await user.click(screen.getByRole('button',{name:'Save name'}));
 await screen.findByText(/Couldn't confirm the saved name/);
 expect((input as HTMLInputElement).disabled).toBe(true);
 await user.click(screen.getByRole('button',{name:'Reload saved name'}));
 expect((await screen.findByLabelText('Name used in replies') as HTMLInputElement).value).toBe('Ada');
 expect((screen.getByRole('button',{name:'Save name'}) as HTMLButtonElement).disabled).toBe(false);
});
it('reopens a collapsed group when its stable shortcut is chosen', async () => {
 const user = userEvent.setup(); renderApp('/settings#settings-reply-name');
 await screen.findByRole('heading',{name:'Settings',level:1});
 const summary = screen.getByText('Advanced',{selector:'summary'});
 expect((summary.parentElement as HTMLDetailsElement).open).toBe(false);
 await user.click(within(screen.getByRole('navigation',{name:'Settings sections'})).getByRole('link',{name:'Phone setup'}));
 expect((summary.parentElement as HTMLDetailsElement).open).toBe(true);
 expect(document.activeElement?.id).toBe('settings-phone-setup');
});
