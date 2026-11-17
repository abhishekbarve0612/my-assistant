// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from '../../../testing';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it('keeps technical configuration behind Advanced, while preserving direct model links', async () => {
  renderApp('/settings');
  const advanced = await screen.findByText('Advanced', {selector:'summary'});
  expect((advanced.parentElement as HTMLDetailsElement).open).toBe(false);
  expect(screen.queryByRole('combobox', {name:'Primary chat model'})).toBeNull();
  await userEvent.click(screen.getByRole('link', {name:'Models'}));
  await waitFor(() => expect((advanced.parentElement as HTMLDetailsElement).open).toBe(true));
  expect(await screen.findByRole('combobox', {name:'Primary chat model'})).toBeTruthy();
});
