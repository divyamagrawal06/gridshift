import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';
import { ArrowRight, Info } from 'lucide-react';
import { BANDS, band, count, currentDays, dayLabel, heatmap, hourLabel, hourRange, isCurrent, loadUpcomingCuts, readable, stampLabel, timeRange } from './cuts';
import type { Cell, CutDay, Loaded } from './cuts';
import './upcoming-cuts.css';

const SHORT_LIST = 6;
const people = (value: number) => `${count(value)} consumer${value === 1 ? '' : 's'}`;
const cellKey = (cell: Cell) => `${cell.district}-${cell.hour}`;
const cellValue = (cell: Cell) => cell.cuts.length > 1 ? `Up to ${people(cell.consumers)}` : people(cell.consumers);

/** Self-contained card: it loads its own data, so it can be placed on any page. */
export default function UpcomingCuts() {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [date, setDate] = useState('');
  useEffect(() => {
    let active = true;
    loadUpcomingCuts().then(result => { if (active) setLoaded(result); });
    return () => { active = false; };
  }, []);

  if (!loaded) return <Frame title="Announced cuts, North and North-West Delhi"><p className="cuts-empty" role="status">Loading announced cuts…</p></Frame>;
  const { data, offline } = loaded;
  if (!data) return <Frame title="Announced cuts, North and North-West Delhi" chip="Not available">
    <p className="cuts-empty" role="status">Announced cuts could not be loaded. Check your connection and open this page again. This does not mean that no cuts are planned.</p>
  </Frame>;

  const now = Date.now();
  const days = currentDays(data, now);
  const day = days.find(item => item.date === date) ?? days[0];
  const fetchedAt = day?.fetched_at ?? data.fetched_at;
  const current = !offline && isCurrent(day?.status ?? data.status, fetchedAt, now);
  return <Frame title={`Announced cuts, ${data.source.coverage}${day ? `, ${dayLabel(day.date)}` : ''}`} chip={current ? 'Latest notice' : 'Saved copy'} current={current}
    footer={<><span>{current ? `Last updated ${stampLabel(fetchedAt)}.` : `${offline ? 'GridShift could not be reached. ' : ''}Saved copy from ${stampLabel(fetchedAt)}. Later changes may be missing.`}</span>
      <a href={data.source.url} target="_blank" rel="noreferrer">Source: {data.source.name} <ArrowRight size={14} /></a></>}>
    {days.length > 1 && <div className="cuts-days" role="group" aria-label="Day">{days.map(item => <button key={item.date} type="button" aria-pressed={item.date === day.date} onClick={() => setDate(item.date)}>{dayLabel(item.date)}</button>)}</div>}
    {day ? <Day key={day.date} day={day} /> : <p className="cuts-empty" role="status">{current ? 'No upcoming cuts are listed in the latest notice. Unplanned cuts can still happen.' : 'No upcoming cuts are in this saved copy. Check the source for newer notices.'}</p>}
  </Frame>;
}

function Frame({ title, chip, current = false, footer, children }: { title: string; chip?: string; current?: boolean; footer?: ReactNode; children: ReactNode }) {
  return <section className="panel source-panel cuts-card" aria-labelledby="cuts-heading">
    <div className="panel-header"><div><span className="section-kicker">PLANNED MAINTENANCE</span><h2 id="cuts-heading">{title}</h2></div>{chip && <span className={`status-chip ${current ? 'clear' : 'unknown'}`}><span />{chip}</span>}</div>
    <p className="cuts-intro">Maintenance cuts announced by Tata Power-DDL, one of Delhi’s electricity companies. Not a forecast, and not all of Delhi.</p>
    {children}
    {footer && <div className="cuts-footer">{footer}</div>}
  </section>;
}

function Day({ day }: { day: CutDay }) {
  const { hours, rows } = useMemo(() => heatmap(day), [day]);
  const cells = rows.flatMap(row => row.cells).filter(cell => cell.cuts.length > 0);
  const busiest = cells.reduce((best, cell) => cell.consumers > best.consumers ? cell : best);
  const [selectedKey, setSelectedKey] = useState(cellKey(busiest));
  const [showAll, setShowAll] = useState(false);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const selected = cells.find(cell => cellKey(cell) === selectedKey) ?? busiest;
  const largest = [...day.cuts].sort((a, b) => b.consumers - a.consumers);

  // Left and right step through every square with a cut; up and down stay in the same hour.
  const move = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const path = event.key === 'ArrowUp' || event.key === 'ArrowDown' ? cells.filter(cell => cell.hour === selected.hour) : cells;
    const next = path[path.indexOf(selected) + step];
    if (next) buttons.current.get(cellKey(next))?.focus();
  };

  return <div className="cuts-layout">
    <div className="cuts-map">
      <h3>Consumers affected, by district and hour</h3>
      <div className="cuts-scroll"><table onKeyDown={move}>
        <thead><tr><th scope="col"><span className="cuts-sr">District</span></th>{hours.map((hour, index) => <th key={hour} scope="col" aria-label={hourRange(hour)}>{hourLabel(hour).text}{(index === 0 || hour === 12) && <small>{hourLabel(hour).half}</small>}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.district}><th scope="row">{readable(row.district)}</th>{row.cells.map(cell => <td key={cell.hour}>{cell.cuts.length === 0 ? <span className="cuts-cell cuts-band-0"><span className="cuts-sr">No cut</span></span> :
          <button type="button" className={`cuts-cell cuts-band-${band(cell.consumers)}`} tabIndex={cell === selected ? 0 : -1} aria-current={cell === selected || undefined}
            ref={node => { if (node) buttons.current.set(cellKey(cell), node); else buttons.current.delete(cellKey(cell)); }}
            aria-label={`${readable(cell.district)}, ${hourRange(cell.hour)}: ${cellValue(cell)}. ${cell.cuts.map(cut => `${readable(cut.area)}, ${timeRange(cut)}, ${count(cut.consumers)}`).join('; ')}`}
            onPointerEnter={() => setSelectedKey(cellKey(cell))} onFocus={() => setSelectedKey(cellKey(cell))} onClick={() => setSelectedKey(cellKey(cell))} />}</td>)}</tr>)}</tbody>
      </table></div>
      <ul className="cuts-legend" aria-label="Consumers per square"><li><i className="cuts-band-0" />No cut</li>{BANDS.map((item, index) => <li key={item.label}><i className={`cuts-band-${index + 1}`} />{item.label}</li>)}</ul>
      <div className="cuts-readout" data-testid="cuts-readout" aria-hidden="true">
        <b>{cellValue(selected)}</b><span>{readable(selected.district)}, {hourRange(selected.hour)}</span>
        <ul>{selected.cuts.map(cut => <li key={`${cut.area}${cut.start}`}><span>{readable(cut.area)}</span><span>{timeRange(cut)}</span><span>{count(cut.consumers)}</span></li>)}</ul>
      </div>
      <p className="cuts-note"><Info size={13} />Point to, tap or use arrow keys on a square for details. A square adds up every cut in that hour, so some consumers may be counted more than once.</p>
    </div>
    <div className="cuts-list">
      <h3>{showAll ? `All ${day.cuts.length} cuts` : 'Largest cuts'}</h3>
      <ol id="cuts-largest" className={showAll ? 'all' : undefined} tabIndex={showAll ? 0 : undefined} aria-label={showAll ? 'All announced cuts' : 'Largest announced cuts'}>{(showAll ? largest : largest.slice(0, SHORT_LIST)).map(cut => <li key={`${cut.zone}${cut.area}${cut.start}`}>
        <div><b>{readable(cut.area)}</b><span>{timeRange(cut)} · {readable(cut.district)}</span></div><strong>{people(cut.consumers)}</strong></li>)}</ol>
      {largest.length > SHORT_LIST && <button type="button" className="text-button" aria-expanded={showAll} aria-controls="cuts-largest" onClick={() => setShowAll(!showAll)}>{showAll ? 'Show largest only' : `Show all ${largest.length} cuts`}</button>}
    </div>
  </div>;
}
