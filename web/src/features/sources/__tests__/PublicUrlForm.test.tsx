// @vitest-environment jsdom
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { afterEach, describe, it, expect, vi } from 'vitest';
import { PublicUrlForm } from '../PublicUrlForm';
import { importPublicUrl } from '../../../api/materialWorkflows';
vi.mock('../../../api/materialWorkflows', () => ({ importPublicUrl: vi.fn() }));
afterEach(() => { cleanup(); window.localStorage.clear(); vi.resetAllMocks(); });
describe('public URL import', () => {
 it('keeps an unconfirmed import locked across remount and never automatically sends it again', async () => {
  vi.mocked(importPublicUrl).mockRejectedValue(new Error('Connection lost'));
  const first = render(<PublicUrlForm workspaceId="url-recovery" onSaved={() => {}} />);
  fireEvent.change(screen.getByLabelText('Public page URL'), { target: { value: 'https://example.com/page' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add public URL' }));
  await screen.findByText('Connection lost'); first.unmount();
  render(<PublicUrlForm workspaceId="url-recovery" onSaved={() => {}} />);
  expect((screen.getByLabelText('Public page URL') as HTMLInputElement).value).toBe('https://example.com/page');
  expect((screen.getByRole('button', { name: 'Add public URL' }) as HTMLButtonElement).disabled).toBe(true);
  expect(importPublicUrl).toHaveBeenCalledTimes(1);
 });
 it('rejects non-public-page protocols without fetching', async () => {
  render(<PublicUrlForm workspaceId="url-protocol" onSaved={() => {}} />);
  fireEvent.change(screen.getByLabelText('Public page URL'), { target: { value: 'file:///etc/passwd' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add public URL' }));
  await screen.findByText('Enter a public http or https URL.'); expect(importPublicUrl).not.toHaveBeenCalled();
 });
});
