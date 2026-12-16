import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { Modal } from './Modal';

function Harness() {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" onClick={() => setOpen(true)}>Open form</button>
    <Modal open={open} title="Add a task" onClose={() => setOpen(false)}>
      <label>Task name <input /></label>
      <button type="button">Save</button>
    </Modal>
  </>;
}

describe('Modal', () => {
  it('starts on the first field, closes on Escape and returns focus to the opener', async () => {
    render(<Harness />);
    const opener = screen.getByRole('button', { name: 'Open form' });
    opener.focus(); fireEvent.click(opener);
    expect(await screen.findByRole('dialog', { name: 'Add a task' })).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole('textbox', { name: 'Task name' }));
    fireEvent.keyDown(document, { key: 'Escape' });
    await screen.findByRole('button', { name: 'Open form' });
    await new Promise(r => setTimeout(r, 400));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });
});
