import { useEffect, useId, useRef, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, motion } from 'motion/react';
import { X } from 'lucide-react';
import styles from './Modal.module.css';

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Trap Tab inside `container`, close on Escape, and give focus back to the opener on close. */
export function useDialogFocus(open: boolean, container: React.RefObject<HTMLElement | null>, onClose: () => void) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    const node = container.current;
    // React's autoFocus does not render an attribute, so start on the first form field, else the first control.
    const first = node?.querySelector<HTMLElement>('input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled])') ?? node?.querySelector<HTMLElement>(FOCUSABLE);
    first?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); close.current(); return; }
      if (event.key !== 'Tab' || !container.current) return;
      const items = [...container.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
      if (!items.length) return;
      const [head, tail] = [items[0], items[items.length - 1]];
      if (event.shiftKey && document.activeElement === head) { event.preventDefault(); tail.focus(); }
      else if (!event.shiftKey && document.activeElement === tail) { event.preventDefault(); head.focus(); }
    };
    document.addEventListener('keydown', onKey);
    const { overflow } = document.body.style;
    document.body.style.overflow = 'hidden';
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = overflow; opener?.focus?.(); };
  }, [open, container]);
}

type Props = { open: boolean; title: string; description?: string; onClose: () => void; children: ReactNode; side?: 'center' | 'right' };

export function Modal({ open, title, description, onClose, children, side = 'center' }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descId = useId();
  useDialogFocus(open, panel, onClose);
  return createPortal(<AnimatePresence>
    {open && <motion.div className={styles.backdrop} data-side={side} onMouseDown={e => e.target === e.currentTarget && onClose()}
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: .18 }}>
      <motion.div ref={panel} role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={description ? descId : undefined}
        className={styles.panel} data-side={side}
        initial={side === 'right' ? { x: 32, opacity: 0 } : { scale: .98, opacity: 0 }}
        animate={side === 'right' ? { x: 0, opacity: 1 } : { scale: 1, opacity: 1 }}
        exit={side === 'right' ? { x: 32, opacity: 0 } : { scale: .98, opacity: 0 }}
        transition={{ duration: .24, ease: [.2, .8, .2, 1] }}>
        <header className={styles.head}>
          <div><h2 id={titleId}>{title}</h2>{description && <p id={descId}>{description}</p>}</div>
          <button type="button" className={styles.close} onClick={onClose} aria-label="Close"><X size={18} aria-hidden /></button>
        </header>
        <div className={styles.body}>{children}</div>
      </motion.div>
    </motion.div>}
  </AnimatePresence>, document.body);
}
