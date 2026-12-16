import { ExternalLink } from 'lucide-react';
import type { EsmiHistoricalSummary } from './types';
import { StatusLabel } from './components/Status';
import styles from './EsmiReportPanel.module.css';

type Props = { report?: EsmiHistoricalSummary | null };

/** Source times are timezone-naive wall clock; format them as given, without converting. */
const wall = (value: string, options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-IN', { ...options, timeZone: 'UTC' }).format(new Date(`${value}Z`));
const stamp = (value: string) => wall(value, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true });
const pad = (hour: number) => String(hour).padStart(2, '0');

function period(report: EsmiHistoricalSummary) {
  const from = wall(report.period_start_local, { day: 'numeric' });
  const to = wall(report.period_end_local, { day: 'numeric', month: 'short', year: 'numeric' });
  return `${from}–${to}`;
}

export default function EsmiReportPanel({ report }: Props) {
  if (!report) {
    return <section className={styles.sheet} aria-labelledby="esmi-heading">
      <header className={styles.head}><h2 id="esmi-heading">ESMI, Prayas Energy Group</h2><StatusLabel kind="unknown">Unavailable offline</StatusLabel></header>
      <p className={styles.lede}>This browser could not load the bundled ESMI summary. Reconnect once to cache it for offline use.</p>
    </section>;
  }

  const observedPct = Math.round(report.observed_minutes * 1000 / report.total_minutes) / 10;
  const hourly = Array.from({ length: 24 }, (_, hour) => ({ hour, minutes: report.no_supply_minutes_by_hour_local[String(hour)] ?? 0 }));
  const max = Math.max(1, ...hourly.map(h => h.minutes));
  const activeHours = hourly.filter(h => h.minutes > 0);
  const events = report.no_supply_events;
  const where = activeHours.length === 1 ? `All ${report.no_supply_minutes} fell between ${pad(activeHours[0].hour)}:00 and ${pad(activeHours[0].hour)}:59.` : `Spread across ${activeHours.length} hours.`;

  return <section className={styles.sheet} aria-labelledby="esmi-heading">
    <header className={styles.head}>
      <div><h2 id="esmi-heading">ESMI, Prayas Energy Group</h2><p className={styles.lede}>Minute-by-minute supply readings from {report.location}, {report.district}, {report.state}, {period(report)}. One location, one month, source local time.</p></div>
      <StatusLabel kind="historical" hint="Measured in the past at one site. It does not describe current supply and does not feed the scheduler.">Historical, observed</StatusLabel>
    </header>

    <dl className={styles.stats}>
      <div><dt>Minute records checked</dt><dd>{report.minute_series_rows.toLocaleString('en-IN')}</dd><small>Contiguous across the period</small></div>
      <div><dt>No-supply minutes</dt><dd>{report.no_supply_minutes.toLocaleString('en-IN')}</dd><small>{report.no_supply_event_count} measured {report.no_supply_event_count === 1 ? 'event' : 'events'}</small></div>
      <div><dt>Unknown minutes</dt><dd>{report.unknown_minutes.toLocaleString('en-IN')}</dd><small>{observedPct}% classified by the source</small></div>
    </dl>

    <figure className={styles.figure}>
      <figcaption><b>Observed no-supply minutes by local hour</b><span>{where}</span></figcaption>
      <div className={styles.heatmap} role="list" aria-label="Observed no-supply minutes by local hour. Unknown no-data minutes are not allocated to hours.">
        {hourly.map(({ hour, minutes }) => <span key={hour} role="listitem" className={styles.cell} data-active={minutes > 0}
          style={{ ['--level' as string]: minutes / max }}
          aria-label={`${pad(hour)}:00, ${minutes} observed no-supply minutes`} title={`${pad(hour)}:00 · ${minutes} observed no-supply minutes`} />)}
      </div>
      <div className={styles.axis} aria-hidden>{hourly.map(({ hour }) => <small key={hour}>{hour % 6 === 0 ? `${pad(hour)}:00` : ''}</small>)}</div>
    </figure>

    {events.length > 0 && <ul className={styles.events}>{events.map((event, index) => <li key={`${event.start_local}-${index}`}>
      <b className="num">{stamp(event.start_local)} – {stamp(event.end_local)}</b><span>{event.duration_minutes} min at or below the 130 V no-supply threshold</span>
    </li>)}</ul>}

    <p className={styles.note}><b>Unknown stays unknown.</b> The source reports {report.unknown_minutes.toLocaleString('en-IN')} minutes with no data; their times are not localized or spread across the hourly chart. The report’s timestamps have no UTC offset, so GridShift does not convert them.</p>
    <footer className={styles.foot}>
      <span>Category totals, minute continuity and no-supply readings were cross-checked against the report series.</span>
      <a href={report.source_url} target="_blank" rel="noreferrer">Open source report <ExternalLink size={14} aria-hidden /></a>
    </footer>
  </section>;
}
