// @vitest-environment jsdom
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { Dialog } from './Dialog';
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it('closes an opted-in dialog from the backdrop but not from its content', () => {
 vi.stubGlobal('PointerEvent', MouseEvent); const close=vi.fn();render(<Dialog title="Example" dismissOnBackdrop onClose={close}><button>Content</button></Dialog>);
 fireEvent.click(screen.getByText('Content'));expect(close).not.toHaveBeenCalled();
 const d=screen.getByRole('dialog');fireEvent.pointerDown(d,{clientX:-10,clientY:-10});fireEvent.click(d,{clientX:-10,clientY:-10});expect(close).toHaveBeenCalledTimes(1);
});
it('does not dismiss a busy dialog from its backdrop', () => {
 vi.stubGlobal('PointerEvent', MouseEvent); const close=vi.fn();render(<Dialog title="Saving" dismissOnBackdrop busy onClose={close}>{null}</Dialog>);
 const d=screen.getByRole('dialog');fireEvent.pointerDown(d,{clientX:-10,clientY:-10});fireEvent.click(d,{clientX:-10,clientY:-10});expect(close).not.toHaveBeenCalled();
});
