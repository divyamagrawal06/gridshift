import { useEffect, useRef, useState } from 'react';
import { LayoutGroup, motion } from 'motion/react';
import { Zap, Check, TriangleAlert } from 'lucide-react';
import type { Schedule, Workflow } from '../../types';
import { durationLabel, hourLabel, timeLabel } from '../../lib/format';
import { hourTicks, nowPosition, outageBands, pct, timelineRows, wholeDay, type TimelineRow } from './timelineModel';
import styles from './Timeline.module.css';

const reflow = { layout: { duration: .4, ease: [.65, 0, .35, 1] as const } };

/** A recommended backup-power run (BackupCard, PR #3), drawn on the power rail. */
export type BackupRun = { start: string; end: string; label: string };

function useNow() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const id = window.setInterval(() => setNow(Date.now()), 60_000); return () => window.clearInterval(id); }, []);
  return now;
}

/** What the row's label says under the task name. The time itself sits on or beside the bar, so nothing needs hovering. */
function detail(row: TimelineRow, risky: boolean) {
  const left = durationLabel(row.task.duration_minutes - row.task.completed_minutes);
  if (row.state === 'scheduled' && risky) return `Due ${timeLabel(row.task.deadline)}, may lose power`;
  if (row.state === 'scheduled') return `${left} · ${row.task.requires_electricity ? 'needs power' : 'no power needed'}`;
  if (row.state === 'done') return 'Done';
  if (row.state === 'unscheduled') return `Not placed: ${row.placement?.reason ?? 'no free slot'}`;
  return `${left} · not scheduled yet`;
}

const barText = (row: TimelineRow) => row.state === 'preview' ? durationLabel(row.task.duration_minutes) : rangeLabel(row.start, row.end);

/** Each hour gets this many pixels, so a 30-minute task is wide enough to hold its time. The grid scrolls sideways if needed. */
const HOUR_PX = 200;
/** Compact range: "10:00 – 10:30 am", keeping am/pm on the start only when the two differ. */
function rangeLabel(start: number, end: number) {
  const a = timeLabel(start), b = timeLabel(end);
  const [aTime, aPeriod] = a.split(' '), [, bPeriod] = b.split(' ');
  return aPeriod === bPeriod ? `${aTime} – ${b}` : `${a} – ${b}`;
}

/** The day as a time grid: hours across, one row per task, power cuts as shaded columns. */
export function Timeline({ workflow, schedule, backup = null, onConfirmCut }: { workflow: Workflow; schedule: Schedule | null; backup?: BackupRun | null; onConfirmCut?: (id: string) => void }) {
  // The grid always shows the whole day; the working hours are the lit part of it.
  const view = wholeDay(workflow);
  const rows = timelineRows(workflow, schedule, view);
  const bands = outageBands(view);
  const ticks = hourTicks(view, 30);
  const now = nowPosition(view, useNow());
  const backupBand = backup ? { left: pct(view, new Date(backup.start).getTime()), right: pct(view, new Date(backup.end).getTime()) } : null;
  const workStart = new Date(workflow.horizon_start).getTime();
  const work = { left: pct(view, workStart), right: pct(view, workStart + workflow.horizon_hours * 3_600_000) };

  const headRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  // Open on the working day: scroll so the hour before work starts is at the left edge.
  useEffect(() => {
    const body = bodyRef.current; if (!body) return;
    const startOfDay = new Date(wholeDay(workflow).horizon_start).getTime();
    const x = Math.max(0, (new Date(workflow.horizon_start).getTime() - startOfDay) / 3_600_000 - 1) * HOUR_PX;
    body.scrollLeft = x; if (headRef.current) headRef.current.scrollLeft = x;
  }, [workflow.horizon_start]);
  const trackPx = view.horizon_hours * HOUR_PX;
  /** A power task the solver left inside a possible (planned) cut, because its deadline left no other room. */
  const risky = (row: TimelineRow) => row.state === 'scheduled' && row.task.requires_electricity
    && bands.some(b => b.outage.status === 'planned' && new Date(b.outage.start).getTime() < row.end && row.start < new Date(b.outage.end).getTime());
  /** Whether the bar's own text fits inside it, measured in pixels at this scale. */
  const room = (row: TimelineRow) => (row.width / 100) * trackPx - (row.task.requires_electricity ? 40 : 22);
  const fits = (row: TimelineRow) => room(row) >= barText(row).length * 7.4;
  /** Too narrow for one line: try the range on two lines ("8:00 –" over "8:30 am"). */
  const stacks = (row: TimelineRow) => row.state === 'scheduled' && Math.max(...barText(row).split(' – ').map(part => part.length + 2)) * 7.4 <= (row.width / 100) * trackPx - 22;

  const ganttStyle = { '--track-w': `${trackPx}px` } as React.CSSProperties;
  // The hours and power rail sit outside the sideways-scrolling body, so they can stick to the top of the page; their sideways scroll follows the body's.
  return <div className={styles.timeline}>
    <div className={styles.headWrap} ref={headRef}><div className={styles.gantt} style={ganttStyle}>

      <div className={styles.head}>
      <div className={styles.axisRow} aria-hidden>
        <span className={styles.dayStart}>Work {timeLabel(workStart)} – {timeLabel(workStart + workflow.horizon_hours * 3_600_000)}</span>
        <div className={styles.axis}>{ticks.map(t => <span key={t.at} data-edge={t.left < 2 ? 'start' : t.left > 98 ? 'end' : undefined} style={{ left: `${t.left}%` }}>{hourLabel(t.at)}</span>)}</div>
      </div>

      <div className={styles.railRow}>
        <span className={styles.railLabel}>Power cuts</span>
        <div className={styles.rail} role="group" aria-label="Power cuts">
          {!bands.length && !backup && <span className={styles.railEmpty}>No power cuts added</span>}
          {bands.map(b => {
            const label = `${b.outage.status === 'planned' ? 'Might go off ' : 'Power off '}${rangeLabel(new Date(b.outage.start).getTime(), new Date(b.outage.end).getTime())}`;
            const planned = b.outage.status === 'planned' && onConfirmCut;
            return <motion.span key={b.outage.id} className={styles.railBand} data-status={b.outage.status} style={{ left: `${b.left}%`, width: `${b.width}%` }}
              initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .3 }}>
              {planned ? <button type="button" className={styles.confirmCut} onClick={() => onConfirmCut(b.outage.id)}
                title="Power will definitely be off: keep all power work out of it">{label}<b>Mark as certain</b></button> : label}
            </motion.span>;
          })}
          {backup && backupBand && <span className={styles.railBand} data-status="backup" style={{ left: `${backupBand.left}%`, width: `${backupBand.right - backupBand.left}%` }}>
            {backup.label} on {timeLabel(backup.start)} – {timeLabel(backup.end)}
          </span>}
        </div>
      </div>
      </div>
    </div></div>
    <div className={styles.scroller} ref={bodyRef} onScroll={e => { if (headRef.current) headRef.current.scrollLeft = e.currentTarget.scrollLeft; }}>
    <div className={styles.gantt} style={ganttStyle}>

      <div className={styles.body}>
        <div className={styles.grid} aria-hidden>
          <span />
          <div className={styles.gridTrack}>
            <span className={styles.offHours} style={{ left: 0, width: `${work.left}%` }} />
            <span className={styles.offHours} style={{ left: `${work.right}%`, right: 0 }} />
            {ticks.map(t => <i key={t.at} className={styles.gridLine} style={{ left: `${t.left}%` }} />)}
            {bands.map(b => <span key={b.outage.id} className={styles.cutColumn} data-status={b.outage.status} style={{ left: `${b.left}%`, width: `${b.width}%` }} />)}
            {now !== null && <span className={styles.now} style={{ left: `${now}%` }}><b>Now</b></span>}
          </div>
        </div>
        <LayoutGroup>
          <ol className={styles.rows} aria-label="Tasks in time order">
            {rows.map(row => <motion.li key={row.task.id} layout="position" transition={reflow} className={styles.row} data-state={row.state}>
              <div className={styles.label}>
                <span className={styles.labelIcon} data-power={row.task.requires_electricity} title={row.task.requires_electricity ? 'Needs power' : 'No power needed'}>
                  {row.task.requires_electricity ? <Zap size={14} aria-label="Needs power" /> : <Check size={14} aria-label="No power needed" />}
                </span>
                <span className={styles.labelText} data-risky={risky(row)}><b>{row.task.title}</b><small>{detail(row, risky(row))}</small></span>
              </div>
              <div className={styles.track}>
                {row.state === 'done' && <span className={styles.chip}><Check size={14} aria-hidden />Done before the cut</span>}
                {(row.state === 'scheduled' || row.state === 'preview') && <motion.span layout transition={reflow} aria-hidden
                  className={styles.bar} data-power={row.task.requires_electricity} data-preview={row.state === 'preview'} data-risky={risky(row)}
                  style={{ left: `${row.left}%`, width: `${row.width}%` }}>
                  {row.task.requires_electricity && (fits(row) || !stacks(row)) && (risky(row) ? <TriangleAlert size={14} aria-hidden /> : <Zap size={13} aria-hidden />)}
                  {fits(row) ? <span>{barText(row)}</span> : stacks(row) ? <span className={styles.stacked}>{barText(row).split(' – ').map((part, i) => <span key={i}>{i === 0 ? `${part} –` : part}</span>)}</span> : null}
                </motion.span>}
                {(row.state === 'scheduled' || row.state === 'preview') && !fits(row) && !stacks(row) && <span aria-hidden className={styles.outside}
                  data-flip={row.left + row.width > 75} style={row.left + row.width > 75 ? { right: `calc(${100 - row.left}% + 8px)` } : { left: `calc(${row.left + row.width}% + 8px)` }}>{barText(row)}</span>}
              </div>
            </motion.li>)}
          </ol>
        </LayoutGroup>
      </div>
      <div className={`${styles.axisRow} ${styles.axisBottom}`} aria-hidden>
        <span />
        <div className={styles.axis}>{ticks.map(t => <span key={t.at} data-edge={t.left < 2 ? 'start' : t.left > 98 ? 'end' : undefined} style={{ left: `${t.left}%` }}>{hourLabel(t.at)}</span>)}</div>
      </div>
    </div>
    </div>
  </div>;
}
