import { useEffect, useRef } from 'react';
import type { Schedule, Workflow } from '../../types';
import { hourLabel } from '../../lib/format';
import { SLOT_MINUTES, slotStates, type SlotState } from './archSlots';
import styles from './DayArches.module.css';

const W = 40, H = 54;
// The home page's arch: straight sides and a round top.
const ARCH = `M2 ${H}V20a18 18 0 0 1 36 0v${H - 20}z`;

/** The day as the home page draws it: one arch per 15 minutes. Gold where the plan uses power, night where a
 *  cut is confirmed, an outline where no power is needed. When a cut lands, the arches it covers flicker off. */
export function DayArches({ workflow, schedule }: { workflow: Workflow; schedule: Schedule | null }) {
  const states = slotStates(workflow, schedule);
  const previous = useRef<SlotState[] | null>(null);
  const before = previous.current;
  useEffect(() => { previous.current = states; });
  const start = new Date(workflow.horizon_start).getTime();
  const cutIndex = states.findIndex((s, i) => s === 'cut' && before && before[i] !== 'cut');
  const counts = { power: states.filter(s => s === 'power').length, cut: states.filter(s => s === 'cut').length };
  const label = `The day in 15-minute arches: ${counts.power * SLOT_MINUTES} minutes of power work planned, ${counts.cut * SLOT_MINUTES} minutes inside a confirmed cut.`;

  return <figure className={styles.figure}>
    <svg className={styles.arches} viewBox={`0 0 ${states.length * W} ${H}`} role="img" aria-label={label}>
      {states.map((state, i) => {
        // Only an arch whose state just changed animates: a new cut flickers off, new power work lights up.
        const changed = before !== null && before[i] !== state;
        const wasLit = before?.[i] === 'power';
        return <g key={`${i}-${state}`} transform={`translate(${i * W} 0)`} className={styles.arch} data-state={state}
          style={{ ['--i' as string]: cutIndex >= 0 ? Math.max(0, i - cutIndex) : 0 }}>
          <path d={ARCH} className={styles.shape} data-enter={changed && state !== 'cut' ? 'true' : undefined} />
          {changed && state === 'cut' && <path d={ARCH} className={styles.flicker} data-from={wasLit ? 'power' : 'free'} />}
        </g>;
      })}
    </svg>
    <div className={styles.hours} aria-hidden>
      {states.map((_, i) => i % 8 === 0 ? <span key={i} style={{ left: `${(i / states.length) * 100}%` }}>{hourLabel(start + i * SLOT_MINUTES * 60_000)}</span> : null)}
    </div>
    <figcaption className={styles.legend}>
      <span><i data-state="power" />Plan uses power</span>
      <span><i data-state="cut" />Confirmed cut</span>
      <span><i data-state="free" />No power needed</span>
      <span className={styles.scale}>Each arch is 15 minutes</span>
    </figcaption>
  </figure>;
}
