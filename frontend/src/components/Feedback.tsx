import { useEffect, useRef, useState, type ReactNode } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { useSeen } from '../lib/useSeen';
import { CircleAlert, CircleCheck, Info, X } from 'lucide-react';
import type { Toast } from '../app/workspace';
import styles from './Feedback.module.css';

const ICON = { info: Info, success: CircleCheck, error: CircleAlert };

export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return <div className={styles.toasts} aria-live="polite" aria-relevant="additions">
    <AnimatePresence initial={false}>
      {toasts.map(toast => { const Icon = ICON[toast.tone]; return <motion.div key={toast.id} layout role={toast.tone === 'error' ? 'alert' : 'status'}
        className={styles.toast} data-tone={toast.tone}
        initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 8 }} transition={{ duration: .24, ease: [.2, .8, .2, 1] }}>
        <Icon size={18} aria-hidden /><span>{toast.text}</span>
        <button type="button" onClick={() => onDismiss(toast.id)} aria-label="Dismiss"><X size={16} aria-hidden /></button>
      </motion.div>; })}
    </AnimatePresence>
  </div>;
}

export function Skeleton({ height = 16, width = '100%', radius = 6 }: { height?: number | string; width?: number | string; radius?: number }) {
  return <span className={styles.skeleton} style={{ height, width, borderRadius: radius }} aria-hidden />;
}

export function EmptyState({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className={styles.empty}>
    {icon && <span className={styles.emptyIcon} aria-hidden>{icon}</span>}
    <h3>{title}</h3>
    {children && <p>{children}</p>}
    {action}
  </div>;
}

/** Counts up to `value` once, the first time it is on screen. The true value is the resting state: a timer
 *  guarantees it lands even if animation frames are paused, so a metric never shows a wrong number. */
/** Which metrics have already counted up this session, so coming back to a page does not replay them. */
const counted = new Set<string>();

export function CountUp({ value, id, format = (n: number) => n.toLocaleString('en-IN') }: { value: number; id?: string; format?: (n: number) => string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useSeen(ref);
  const reduced = useReducedMotion();
  const played = useRef(false);
  const [shown, setShown] = useState(value);
  useEffect(() => {
    const canObserve = typeof IntersectionObserver !== 'undefined';
    const key = id ? `${id}:${value}` : null;
    if (reduced || !canObserve || played.current || !inView || value === 0 || (key && counted.has(key))) { setShown(value); return; }
    played.current = true;
    if (key) counted.add(key);
    const start = performance.now(); let frame = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / 400);
      setShown(Math.round(value * (1 - (1 - t) ** 3)));
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    setShown(0); frame = requestAnimationFrame(tick);
    const settle = window.setTimeout(() => { cancelAnimationFrame(frame); setShown(value); }, 600);
    return () => { cancelAnimationFrame(frame); window.clearTimeout(settle); setShown(value); };
  }, [value, inView, reduced, id]);
  // Tabular digits only while counting (no width jitter); the settled value uses proportional figures.
  return <span ref={ref} className={shown === value ? undefined : 'num'}>{format(shown)}</span>;
}
