import { Bolt, Check, Clock3, ExternalLink, MapPin } from 'lucide-react';
import type { EsmiHistoricalSummary } from './types';

type Props = { report?: EsmiHistoricalSummary | null };

const localStamp = (value: string) => new Intl.DateTimeFormat('en-IN', {
  day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: true,
  timeZone: 'UTC',
}).format(new Date(`${value}Z`));

export default function EsmiReportPanel({ report }: Props) {
  if (!report) {
    return <section className="panel source-panel esmi-report-panel" aria-labelledby="esmi-heading">
      <div className="panel-header"><div><span className="section-kicker">VERIFIED HISTORICAL SAMPLE</span><h2 id="esmi-heading">ESMI · Prayas Energy Group</h2></div><span className="status-chip unknown"><span />Data unavailable offline</span></div>
      <p className="panel-subtitle">This browser could not load the bundled ESMI summary. Reconnect to load the verified report.</p>
    </section>;
  }

  const observedPct = Math.round(report.observed_minutes * 100 / report.total_minutes * 10) / 10;
  const events = report.no_supply_events;
  const hourly = Array.from({ length: 24 }, (_, hour) => ({
    hour,
    minutes: report.no_supply_minutes_by_hour_local[String(hour)] ?? 0,
  }));

  return <section className="panel source-panel esmi-report-panel" aria-labelledby="esmi-heading">
    <div className="panel-header"><div><span className="section-kicker">VERIFIED HISTORICAL SAMPLE</span><h2 id="esmi-heading">ESMI · Prayas Energy Group</h2></div><span className="status-chip historic"><span />Observed data</span></div>
    <p className="panel-subtitle">One inspected WatchYourPower report for {report.location}, {report.district}, {report.state}. Historical evidence only; it does not describe current supply or forecast outages.</p>
    <div className="esmi-sample-meta"><span><MapPin size={14} />{report.location}, {report.state}</span><span><Clock3 size={14} />1–31 Mar 2018 · source local time</span></div>
    <div className="esmi-sample-stats">
      <div><b>{report.minute_series_rows.toLocaleString('en-IN')}</b><span>minute records checked</span><small><Check size={12} />contiguous across the month</small></div>
      <div><b>{report.no_supply_minutes.toLocaleString('en-IN')}</b><span>no-supply minutes</span><small>{report.no_supply_event_count} source-measured event</small></div>
      <div><b>{report.unknown_minutes.toLocaleString('en-IN')}</b><span>unknown minutes</span><small>{observedPct}% classified by source</small></div>
    </div>
    <div className="esmi-chart-block">
      <div className="esmi-chart-heading"><div><b><Bolt size={14} />Observed no-supply minutes by local hour</b><span>All {report.no_supply_minutes} observed minutes fell within 13:00–13:59.</span></div><small>March 2018</small></div>
      <div className="esmi-hour-heatmap" role="list" aria-label="Observed no-supply minutes by local hour. Unknown no-data minutes are not allocated to hours.">
        {hourly.map(({ hour, minutes }) => <span className="esmi-hour-cell" role="listitem" key={hour}
          aria-label={`${String(hour).padStart(2, '0')}:00, ${minutes} observed no-supply minutes`}
          title={`${String(hour).padStart(2, '0')}:00 · ${minutes} observed no-supply minutes`}
          data-active={minutes > 0} />)}
      </div>
      <div className="esmi-hour-axis" aria-hidden="true">{hourly.map(({ hour }) => <small key={hour}>{hour % 3 === 0 ? String(hour).padStart(2, '0') : ''}</small>)}</div>
      {events.map((event, index) => <div className="esmi-event" key={`${event.start_local}-${index}`}><span className="esmi-event-marker"><Bolt size={14} /></span><div><b>{localStamp(event.start_local)}–{localStamp(event.end_local)}</b><span>{event.duration_minutes} min at or below ESMI’s 130 V no-supply threshold</span></div></div>)}
    </div>
    <div className="esmi-unknown-note"><b>Unknown stays unknown.</b> The source reports {report.unknown_minutes.toLocaleString('en-IN')} minutes with no data; their times are not localized or spread across the hourly chart. The report’s timestamps have no UTC offset, so GridShift does not convert them.</div>
    <div className="data-source-footer esmi-source-footer"><div><Check size={15} /><span>Category totals, minute continuity and no-supply readings cross-checked against the report series.</span></div><a href={report.source_url} target="_blank" rel="noreferrer">Open source report <ExternalLink size={14} /></a></div>
  </section>;
}
