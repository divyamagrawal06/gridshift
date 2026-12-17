import { ExternalLink } from 'lucide-react';
import type { EsmiHistoricalSummary } from './types';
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
      <header className={styles.head}><h2 id="esmi-heading">ESMI, Prayas Energy Group</h2></header>
      <p className={styles.lede}>Not available offline.</p>
    </section>;
  }

  const hourly = Array.from({ length: 24 }, (_, hour) => ({ hour, minutes: report.no_supply_minutes_by_hour_local[String(hour)] ?? 0 }));
  const max = Math.max(1, ...hourly.map(h => h.minutes));
  const events = report.no_supply_events;

  return <section className={styles.sheet} aria-labelledby="esmi-heading">
    <header className={styles.head}>
      <div><h2 id="esmi-heading">ESMI, Prayas Energy Group</h2><p className={styles.lede}>Minute-by-minute supply readings, {report.location}, {period(report)}.</p></div>
    </header>

    <dl className={styles.stats}>
      <div><dt>Minute records checked</dt><dd>{report.minute_series_rows.toLocaleString('en-IN')}</dd></div>
      <div><dt>No-supply minutes</dt><dd>{report.no_supply_minutes.toLocaleString('en-IN')}</dd></div>
      <div><dt>Unknown minutes</dt><dd>{report.unknown_minutes.toLocaleString('en-IN')}</dd></div>
    </dl>

    <figure className={styles.figure}>
      <figcaption><b>No-supply minutes by hour</b></figcaption>
      <div className={styles.heatmap} role="list" aria-label="Observed no-supply minutes by local hour. Unknown no-data minutes are not allocated to hours.">
        {hourly.map(({ hour, minutes }) => <span key={hour} role="listitem" className={styles.cell} data-active={minutes > 0}
          style={{ ['--level' as string]: minutes / max }}
          aria-label={`${pad(hour)}:00, ${minutes} observed no-supply minutes`} title={`${pad(hour)}:00 · ${minutes} observed no-supply minutes`} />)}
      </div>
      <div className={styles.axis} aria-hidden>{hourly.map(({ hour }) => <small key={hour}>{hour % 6 === 0 ? `${pad(hour)}:00` : ''}</small>)}</div>
    </figure>

    {events.length > 0 && <ul className={styles.events}>{events.map((event, index) => <li key={`${event.start_local}-${index}`}>
      <b className="num">{stamp(event.start_local)} – {stamp(event.end_local)}</b><span>{event.duration_minutes} min</span>
    </li>)}</ul>}

    <footer className={styles.foot}>
      <span />
      <a href={report.source_url} target="_blank" rel="noreferrer">Open source report <ExternalLink size={14} aria-hidden /></a>
    </footer>
  </section>;
}
