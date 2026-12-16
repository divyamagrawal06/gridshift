import { useEffect, useId, useState } from 'react';
import { LayoutGroup, motion } from 'motion/react';
import { Zap, Check, CircleSlash } from 'lucide-react';
import type { Schedule, Workflow } from '../../types';
import { durationLabel, hourLabel, timeLabel } from '../../lib/format';
import { PHONE, useMedia } from '../../lib/useMedia';
import { hourTicks, nowPosition, outageBands, pct, timelineRows, type Band, type TimelineRow } from './timelineModel';
import styles from './Timeline.module.css';

const reflow = { layout: { duration: .4, ease: [.65, 0, .35, 1] as const } };

function useNow() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const id = window.setInterval(() => setNow(Date.now()), 60_000); return () => window.clearInterval(id); }, []);
  return now;
}

function rowSummary(row: TimelineRow) {
  const power = row.task.requires_electricity ? 'needs power' : 'no power needed';
  if (row.state === 'scheduled') return `${row.task.title}, ${timeLabel(row.start)} to ${timeLabel(row.end)}, ${power}`;
  if (row.state === 'done') return `${row.task.title}, done`;
  if (row.state === 'unscheduled') return `${row.task.title}, not placed: ${row.placement?.reason ?? 'no slot'}`;
  return `${row.task.title}, ${durationLabel(row.task.duration_minutes)}, ${power}, not scheduled yet`;
}

/** Bars narrower than this share of the day carry their time beside them instead of inside. */
const NARROW = 15;
const barLabel = (row: TimelineRow) => row.state === 'preview' ? durationLabel(row.task.duration_minutes) : `${timeLabel(row.start)} – ${timeLabel(row.end)}`;

function BandLabel({ band }: { band: Band }) {
  return <>{band.outage.status === 'confirmed' ? 'Confirmed outage' : 'Planned outage'} {timeLabel(band.outage.start)}–{timeLabel(band.outage.end)}</>;
}

/** A recommended backup-power run (BackupCard, PR #3), drawn on the supply rail. */
export type BackupRun = { start: string; end: string; label: string };

/** The schedule as a timeline with the supply rail above it. On phones it becomes an agenda. */
export function Timeline({ workflow, schedule, backup = null }: { workflow: Workflow; schedule: Schedule | null; backup?: BackupRun | null }) {
  const phone = useMedia(PHONE);
  return phone ? <Agenda workflow={workflow} schedule={schedule} backup={backup} /> : <Gantt workflow={workflow} schedule={schedule} backup={backup} />;
}

function Gantt({ workflow, schedule, backup }: { workflow: Workflow; schedule: Schedule | null; backup: BackupRun | null }) {
  const rows = timelineRows(workflow, schedule);
  const bands = outageBands(workflow);
  const ticks = hourTicks(workflow);
  const now = nowPosition(workflow, useNow());
  const [active, setActive] = useState<string | null>(null);
  const tipId = useId();
  const activeRow = rows.find(r => r.task.id === active);
  // Bands already there when the page opens are drawn in place; only a newly added outage drops in.
  const [initialBands] = useState(() => new Set(bands.map(b => b.outage.id)));
  const backupBand = backup ? { left: pct(workflow, new Date(backup.start).getTime()), width: pct(workflow, new Date(backup.end).getTime()) - pct(workflow, new Date(backup.start).getTime()) } : null;

  return <div className={styles.gantt}>
    <div className={styles.axisRow} aria-hidden>
      <span />
      <div className={styles.axis}>{ticks.map(t => <span key={t.at} data-edge={t.left < 3 ? 'start' : t.left > 97 ? 'end' : undefined} style={{ left: `${t.left}%` }}>{hourLabel(t.at)}</span>)}</div>
    </div>
    <div className={styles.railRow}>
      <span className={styles.railLabel}>Supply</span>
      <div className={styles.rail} role="img" aria-label={bands.length ? `Supply: ${bands.map(b => `${b.outage.status} outage ${timeLabel(b.outage.start)} to ${timeLabel(b.outage.end)}`).join('; ')}${backup ? `; ${backup.label} running ${timeLabel(backup.start)} to ${timeLabel(backup.end)}` : ''}; unknown at all other times` : 'Supply unknown all day: no outage windows added'}>
        {bands.map(b => <motion.span key={b.outage.id} title={`${b.outage.status === 'confirmed' ? 'Confirmed' : 'Planned'} outage, ${timeLabel(b.outage.start)} to ${timeLabel(b.outage.end)}`} className={styles.railBand} data-status={b.outage.status} style={{ left: `${b.left}%`, width: `${b.width}%` }}
          initial={initialBands.has(b.outage.id) ? false : { opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .3, ease: [.2, .8, .2, 1] }}>
          <span className={styles.railText}>{b.outage.status === 'confirmed' ? 'Confirmed' : 'Planned'}, {timeLabel(b.outage.start)}–{timeLabel(b.outage.end)}</span>
        </motion.span>)}
        {backup && backupBand && <motion.span className={styles.railBand} data-status="backup" style={{ left: `${backupBand.left}%`, width: `${backupBand.width}%` }}
          title={`${backup.label} on, ${timeLabel(backup.start)} to ${timeLabel(backup.end)}`} initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .3, ease: [.2, .8, .2, 1] }}>
          <span className={styles.railText}>{backup.label} on, {timeLabel(backup.start)}–{timeLabel(backup.end)}</span>
        </motion.span>}
      </div>
    </div>
    <div className={styles.body}>
      <div className={styles.grid} aria-hidden>
        <span />
        <div className={styles.gridTrack}>
          {ticks.map(t => <i key={t.at} className={styles.gridLine} style={{ left: `${t.left}%` }} />)}
          {bands.map(b => <span key={b.outage.id} className={styles.bodyBand} data-status={b.outage.status} style={{ left: `${b.left}%`, width: `${b.width}%` }} />)}
          {now !== null && <span className={styles.now} style={{ left: `${now}%` }}><b>Now</b></span>}
        </div>
      </div>
      <LayoutGroup>
        <ol className={styles.rows} aria-label="Tasks in time order">
          {rows.map(row => <motion.li key={row.task.id} layout="position" transition={reflow} className={styles.row} data-state={row.state}>
            <div className={styles.label}>
              <span className={styles.labelIcon} data-power={row.task.requires_electricity}>{row.task.requires_electricity ? <Zap size={14} aria-hidden /> : <Check size={14} aria-hidden />}</span>
              <span className={styles.labelText}><b>{row.task.title}</b><small>{row.task.resources.join(', ') || 'Anyone'}</small></span>
            </div>
            <div className={styles.track}>
              {row.state === 'done' && <span className={styles.doneChip}><Check size={13} aria-hidden />Done</span>}
              {row.state === 'unscheduled' && <span className={styles.noSlot}><CircleSlash size={13} aria-hidden />{row.placement?.reason ?? 'No slot'}</span>}
              {(row.state === 'scheduled' || row.state === 'preview') && <motion.button type="button" layout transition={reflow}
                className={styles.bar} data-power={row.task.requires_electricity} data-preview={row.state === 'preview'}
                style={{ left: `${row.left}%`, width: `${row.width}%` }} aria-label={rowSummary(row)} aria-describedby={active === row.task.id ? tipId : undefined}
                onMouseEnter={() => setActive(row.task.id)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(row.task.id)} onBlur={() => setActive(null)}
                onClick={() => setActive(current => current === row.task.id ? null : row.task.id)} aria-expanded={active === row.task.id}>
                {row.width >= NARROW && <span className={styles.barText}>{barLabel(row)}</span>}
              </motion.button>}
              {(row.state === 'scheduled' || row.state === 'preview') && row.width < NARROW && <motion.span aria-hidden layout transition={reflow} className={styles.outsideText}
                style={{ left: `calc(${row.left + row.width}% + 8px)` }}>{barLabel(row)}</motion.span>}
              {activeRow?.task.id === row.task.id && <div role="tooltip" id={tipId} className={styles.tip} style={{ left: `min(${row.left}%, calc(100% - 260px))` }}>
                <b>{row.task.title}</b>
                <span>{row.state === 'preview' ? 'Not scheduled yet' : `${timeLabel(row.start)} – ${timeLabel(row.end)}`} · {durationLabel(row.task.duration_minutes - row.task.completed_minutes)}{row.task.completed_minutes ? ` left of ${durationLabel(row.task.duration_minutes)}` : ''}</span>
                <span>Due by {timeLabel(row.task.deadline)} · priority {row.task.priority} of 5</span>
                <span>{row.task.requires_electricity ? `Needs power · checkpoint every ${durationLabel(row.task.checkpoint_minutes)}` : 'No power needed · can run during a cut'}</span>
              </div>}
            </div>
          </motion.li>)}
        </ol>
      </LayoutGroup>
    </div>
  </div>;
}

type AgendaItem = { kind: 'task'; row: TimelineRow; at: number } | { kind: 'band'; band: Band; at: number };

function Agenda({ workflow, schedule, backup }: { workflow: Workflow; schedule: Schedule | null; backup: BackupRun | null }) {
  const rows = timelineRows(workflow, schedule);
  const bands = outageBands(workflow);
  const items: AgendaItem[] = [
    ...rows.filter(r => r.state === 'scheduled' || r.state === 'preview').map(row => ({ kind: 'task' as const, row, at: row.start })),
    ...bands.map(band => ({ kind: 'band' as const, band, at: new Date(band.outage.start).getTime() - 1 })),
  ].sort((a, b) => a.at - b.at);
  const rest = rows.filter(r => r.state === 'done' || r.state === 'unscheduled');
  return <div className={styles.agenda}>
    {backup && <p className={styles.agendaBand} data-status="backup">{backup.label} on, {timeLabel(backup.start)}–{timeLabel(backup.end)}<small>Power tasks can run on backup in this window</small></p>}
    <LayoutGroup>
      <ol aria-label="Tasks in time order">
        {items.map(item => item.kind === 'band'
          ? <motion.li key={item.band.outage.id} layout="position" transition={reflow} className={styles.agendaBand} data-status={item.band.outage.status}><BandLabel band={item.band} /><small>{item.band.outage.status === 'confirmed' ? 'Power tasks avoid this window' : 'Power tasks are nudged away'}</small></motion.li>
          : <motion.li key={item.row.task.id} layout="position" transition={reflow} className={styles.agendaItem} data-power={item.row.task.requires_electricity}>
            <time>{item.row.state === 'preview' ? durationLabel(item.row.task.duration_minutes) : timeLabel(item.row.start)}</time>
            <div><b>{item.row.task.title}</b><span>{item.row.state === 'preview' ? 'Not scheduled yet' : `until ${timeLabel(item.row.end)}`} · {item.row.task.requires_electricity ? 'needs power' : 'no power needed'}</span></div>
          </motion.li>)}
      </ol>
    </LayoutGroup>
    {rest.length > 0 && <ul className={styles.agendaRest} aria-label="Done or not placed">
      {rest.map(r => <li key={r.task.id} data-state={r.state}>{r.state === 'done' ? <Check size={14} aria-hidden /> : <CircleSlash size={14} aria-hidden />}<b>{r.task.title}</b><span>{r.state === 'done' ? 'Done' : r.placement?.reason ?? 'Not placed'}</span></li>)}
    </ul>}
  </div>;
}
