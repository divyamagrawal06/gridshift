import { useId, useState, type ReactNode } from 'react';
import styles from './Status.module.css';

export type StatusKind = 'confirmed' | 'planned' | 'historical' | 'unknown' | 'power' | 'flexible' | 'simulated';

const LABEL: Record<StatusKind, string> = {
  confirmed: 'Confirmed outage', planned: 'Planned outage', historical: 'Historical', unknown: 'Unknown',
  power: 'Needs power', flexible: 'No power needed', simulated: 'Simulated',
};

/** A small swatch in the status's pattern. Decorative: always sits next to a text label. */
export function Swatch({ kind }: { kind: StatusKind }) {
  return <span className={styles.swatch} data-kind={kind} aria-hidden />;
}

/** Status label: pattern swatch + words, with an optional explanation shown on hover/focus. */
export function StatusLabel({ kind, children, hint }: { kind: StatusKind; children?: ReactNode; hint?: string }) {
  const label = <span className={styles.label} data-kind={kind}><Swatch kind={kind} />{children ?? LABEL[kind]}</span>;
  return hint ? <Hint text={hint}>{label}</Hint> : label;
}

/** Accessible tooltip: the trigger is focusable and describes itself with the hint text. */
export function Hint({ text, children }: { text: string; children: ReactNode }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return <span className={styles.hintWrap} onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
    <span tabIndex={0} aria-describedby={id} className={styles.hintTrigger} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
      onKeyDown={e => e.key === 'Escape' && setOpen(false)}>{children}</span>
    <span role="tooltip" id={id} className={styles.tip} data-open={open}>{text}</span>
  </span>;
}
