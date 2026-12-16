import { useEffect, useRef, useState } from 'react';
import { BatteryCharging, Check, CircleHelp, PhoneCall, RotateCcw, TriangleAlert, WifiOff, X, Zap, ZapOff } from 'lucide-react';
import { LiveError, resetDemo, useLivePlan } from './live';
import type { LiveDay, LiveJob, LivePlan, LiveRun, LiveStatus } from './live';
import './live.css';

export { PhoneCall as LiveIcon };

const PIN_KEY = 'gridshift-demo-pin';
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const IST_OFFSET = 5.5 * HOUR;
const MAX_ROWS = 6;

const ms = (value: string) => new Date(value).getTime();
const clock = (value: string | number) => new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit', hour12: true, timeZone: 'Asia/Kolkata' }).format(new Date(value)).toUpperCase();
const rupees = (value: number) => `₹${Math.round(value).toLocaleString('en-IN')}`;
const orders = (count: number) => `${count} ${count === 1 ? 'job' : 'jobs'}`;
const ACTIONS: Record<string, string> = {
  day_saved: 'Today’s jobs saved', plan_checked: 'Plan checked', power_cut: 'Power cut reported', power_back: 'Power is back', job_done: 'Job finished', job_not_done: 'Job put back in the plan',
  generator_checked: 'Generator question answered', generator_saved: 'Generator run added to the plan', generator_not_needed: 'Generator not needed', demo_reset: 'Demo reset',
};

/** `?view=live` opens this page directly, so a refresh in the middle of a demo stays here. */
export const opensLive = () => new URLSearchParams(window.location.search).get('view') === 'live';
function markAddress(open: boolean) {
  const url = new URL(window.location.href);
  if (open) url.searchParams.set('view', 'live'); else url.searchParams.delete('view');
  window.history.replaceState(window.history.state, '', url);
}

export default function LivePage() {
  const { plan, status, readAt, show } = useLivePlan();
  useEffect(() => { markAddress(true); return () => markAddress(false); }, []);
  // Highlight what changes while the page is open, not the first thing it shows.
  const first = useRef<number | null>(null);
  if (first.current === null && plan) first.current = plan.revision;
  const fresh = plan !== null && plan.revision !== first.current;

  return <div className="live-page">
    <div className="live-top">
      <div aria-live="polite"><h1>Live call</h1>{plan?.has_day && <p className={`live-last${fresh ? ' live-changed' : ''}`} key={plan.revision}>Last change: <b>{ACTIONS[plan.last_action] ?? 'Plan updated'}</b> at {clock(plan.revision)}</p>}</div>
      <div className="live-tools"><Connection status={status} /><ResetDemo onReset={show} /></div>
    </div>
    {status === 'lost' && <div className="live-lost" role="alert"><WifiOff aria-hidden="true" /><div><b>Not connected</b><span>{plan ? `This is the plan from ${clock(readAt)}. It may be out of date. Trying again…` : 'GridShift cannot be reached. Trying again…'}</span></div></div>}
    {plan === null ? status !== 'lost' && <div className="panel live-empty"><h2>Connecting…</h2></div>
      : plan.has_day ? <div className={`live-body ${status === 'lost' ? 'live-stale' : ''}`}><Day plan={plan} fresh={fresh} /></div>
      : <div className={`panel live-empty ${status === 'lost' ? 'live-stale' : ''}`}><h2>No jobs saved yet</h2><p>Call GridShift and say what work there is today. It will appear here.</p></div>}
  </div>;
}

function Connection({ status }: { status: LiveStatus }) {
  return <span className={`live-connection ${status}`}><i aria-hidden="true" />{status === 'live' ? 'Live' : status === 'lost' ? 'Not connected' : 'Checking…'}</span>;
}

function Day({ plan, fresh }: { plan: LiveDay; fresh: boolean }) {
  const mark = fresh ? ' live-changed' : '';
  const cut = plan.cut;
  const run = plan.generator;
  const [Icon, heading, detail] = plan.power === 'off' && cut ? [ZapOff, 'Power is off', `${cut.guess ? 'Guess: back' : 'Back'} at about ${clock(cut.end)}`]
    : plan.power === 'generator' && run?.end ? [BatteryCharging, 'Generator is on', `until ${clock(run.end)}. Grid power is off.`]
    : plan.power === 'check' && cut ? [CircleHelp, 'Is the power back?', `It was expected at about ${clock(cut.end)}`]
    : [Zap, 'No power cut reported', 'Machine work can run'];
  const now = plan.jobs.filter(job => job.status === 'now').sort((a, b) => ms(b.end!) - ms(a.end!));
  const later = plan.jobs.filter(job => job.status === 'later');
  const left = plan.jobs.filter(job => job.status !== 'done');
  const atRisk = left.filter(job => job.at_risk);
  const answer = plan.answer ?? plan.generator;
  const main = now[0];
  return <>
    <section className={`live-power ${plan.power}${mark}`} key={`power-${plan.power}-${cut?.end}-${run?.end}`} aria-label="Power"><Icon aria-hidden="true" /><h2>{heading}</h2><p>{detail}</p></section>
    <section className={`panel live-now${mark}`} key={`now-${now.map(job => `${job.id}${job.end}`)}-${later[0]?.id}${later[0]?.start}`} aria-label="Do now">
      <span className="live-label">Do now</span>
      {main ? <><h2>{main.title}</h2><p>until {clock(main.end!)}</p>{now.length > 1 && <p className="live-also">Also running: {now.slice(1).map(job => `${job.title}, until ${clock(job.end!)}`).join('; ')}</p>}</>
        : <h2>{left.length ? 'Nothing can be done right now' : 'All jobs are done'}</h2>}
      {later[0] && <div className="live-next"><span className="live-label">Next</span><b>{later[0].title}</b><span>at {clock(later[0].start!)}</span></div>}
    </section>
    <section className={`panel live-orders ${atRisk.length ? 'risk' : 'safe'}${mark}`} key={`orders-${atRisk.map(job => job.id)}-${left.length === 0}-${run?.chosen}`} aria-label="Jobs at risk">
      {atRisk.length ? <><h2><TriangleAlert aria-hidden="true" />{orders(atRisk.length)} at risk</h2><ul>{atRisk.slice(0, 4).map(job => <li key={job.id}><b>{job.title}</b><span>{job.status === 'unscheduled' ? 'no time left today' : `due ${clock(job.due)}`}</span></li>)}</ul>{atRisk.length > 4 && <p>and {atRisk.length - 4} more</p>}</>
        : <><h2><Check aria-hidden="true" />{left.length ? 'Everything is on time' : 'Nothing left to do'}</h2>{run && <Saved run={run} jobs={plan.jobs} />}</>}
    </section>
    <section className={`panel live-generator${mark}`} key={`generator-${answer?.asked_at}-${answer?.end}-${answer?.chosen}-${answer?.cost_rupees}`} aria-label="Generator">
      <span className="live-label">Generator{answer?.recommended && <em>{answer.chosen ? 'In the plan' : 'Suggested'}</em>}</span>
      {answer ? <GeneratorAnswer run={answer} jobs={plan.jobs} /> : <p className="live-hint">{plan.power === 'off' ? 'Ask: “Generator chalaun kya?”' : 'Only needed during a power cut.'}</p>}
    </section>
    <Timeline plan={plan} />
  </>;
}

const titles = (jobs: LiveJob[], ids: string[]) => jobs.filter(job => ids.includes(job.id)).map(job => job.title);

function Saved({ run, jobs }: { run: LiveRun; jobs: LiveJob[] }) {
  const saved = titles(jobs, run.saved_job_ids);
  return saved.length ? <p><b>{orders(saved.length)} saved by the generator:</b> {saved.join(', ')}</p> : null;
}

function GeneratorAnswer({ run, jobs }: { run: LiveRun; jobs: LiveJob[] }) {
  if (!run.recommended || !run.start || !run.end) {
    return <><h2>Don’t run it</h2><p>{run.at_risk_job_ids.length ? (run.shortest_proven ? `No run of up to ${run.max_minutes} minutes saves a job.` : 'No run that saves a job was found in time.') : 'All work fits around the cut.'}{run.guess && ' This depends on the guessed return time.'}</p></>;
  }
  const stillAtRisk = titles(jobs, run.at_risk_job_ids);
  return <>
    <h2>{clock(run.start)} to {clock(run.end)}</h2>
    <div className="live-cost"><div><b>{rupees(run.cost_rupees)}</b><span>for {run.minutes} minutes</span></div>{run.whole_cut_minutes > run.minutes && <div className="compare"><b>{rupees(run.whole_cut_cost_rupees)}</b><span>{run.limited ? `for its ${run.whole_cut_minutes} minute limit` : run.rest_of_cut ? 'for the rest of the cut' : 'for the whole cut'}</span></div>}</div>
    <p>{`${run.chosen ? 'Saves' : 'Would save'} ${orders(run.saved_job_ids.length)}. `}{stillAtRisk.length > 0 && `Still at risk: ${stillAtRisk.join(', ')}. `}{run.shortest_proven && 'Shortest run that saves this much work. '}{run.example_rate ? `Example rate: ${rupees(run.cost_per_hour)} an hour. ` : `At ${rupees(run.cost_per_hour)} an hour. `}{run.guess && 'Depends on the guessed return time.'}</p>
  </>;
}

function Timeline({ plan }: { plan: LiveDay }) {
  const jobs = plan.jobs.filter(job => job.start && job.end && job.status !== 'done');
  const hidden = jobs.length - MAX_ROWS;
  const run = plan.generator ?? (plan.answer?.recommended ? plan.answer : null);
  const now = ms(plan.server_time);
  const from = Math.min(now, ms(plan.planned_at), ...(plan.cut ? [ms(plan.cut.start)] : []));
  const to = Math.max(now + HOUR, ...jobs.map(job => ms(job.end!)), ...(plan.cut ? [ms(plan.cut.end)] : []));
  const span = to - from;
  const at = (value: number) => Math.max(0, Math.min(100, (value - from) / span * 100));
  const box = (start: string, end: string) => ({ left: `${at(ms(start))}%`, width: `${at(ms(end)) - at(ms(start))}%` });
  const step = Math.ceil(span / HOUR / 7) * HOUR;
  const ticks: number[] = [];
  for (let tick = Math.ceil((from + IST_OFFSET) / HOUR) * HOUR - IST_OFFSET; tick <= to; tick += step) ticks.push(tick);
  const done = plan.jobs.filter(job => job.status === 'done').length;
  return <section className="panel live-timeline" aria-label="Timeline">
    <div className="live-key"><span className="live-label">Today</span>{plan.cut && <span><i className="cut" />Power cut</span>}{run && <span><i className={run.chosen ? 'run' : 'run suggested'} />{run.chosen ? 'Generator' : 'Suggested generator run'}</span>}<span><i className="power" />Needs power</span><span><i className="flex" />Can run without power</span>{jobs.some(job => job.at_risk) && <span><i className="risk" />Late</span>}{done > 0 && <span className="live-done"><Check aria-hidden="true" />{done} done</span>}</div>
    <div className="live-chart">
      <div className="live-axis">{ticks.map(tick => <span key={tick} style={{ left: `${at(tick)}%` }}>{clock(tick).replace(':00', '')}</span>)}</div>
      <div className="live-rows">
        <div className="live-bands" aria-hidden="true">{ticks.map(tick => <i key={tick} className="tick" style={{ left: `${at(tick)}%` }} />)}{plan.cut && <i className="cut" style={box(plan.cut.start, plan.cut.end)} />}{run?.start && run.end && <i className={run.chosen ? 'run' : 'run suggested'} style={box(run.start, run.end)} />}<i className="now" style={{ left: `${at(now)}%` }} /></div>
        {jobs.slice(0, MAX_ROWS).map(job => <div className="live-row" key={job.id}><b>{job.title}</b><div><span title={`${clock(job.start!)} to ${clock(job.end!)}`} className={`live-bar ${job.needs_power ? 'power' : 'flex'}${job.at_risk ? ' risk' : ''}`} style={box(job.start!, job.end!)}><em>{clock(job.start!)} to {clock(job.end!)}</em></span></div></div>)}
      </div>
    </div>
    {hidden > 0 && <p className="live-more">and {orders(hidden)} more</p>}
  </section>;
}

function savedPin(): string { try { return sessionStorage.getItem(PIN_KEY) ?? ''; } catch { return ''; } }
function keepPin(pin: string) { try { if (pin) sessionStorage.setItem(PIN_KEY, pin); else sessionStorage.removeItem(PIN_KEY); } catch { /* Ask again next time. */ } }

/** Puts the demo shop back to the start. Asks for the PIN once per browser tab. */
function ResetDemo({ onReset }: { onReset: (plan: LivePlan) => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [pin, setPin] = useState('');
  const close = () => { setAsking(false); setPin(''); setError(''); };
  const reset = async (value: string) => {
    setBusy(true); setError('');
    try {
      onReset(await resetDemo(value));
      keepPin(value);
      close();
    } catch (reason) {
      const status = reason instanceof LiveError ? reason.status : 0;
      if (status === 401) keepPin('');
      setPin('');
      setError(status === 401 ? 'That PIN did not work. Try again.' : status === 503 ? 'Reset is not set up on this server.' : 'Could not reach GridShift. Try again.');
      setAsking(true);
    } finally { setBusy(false); }
  };
  return <>
    <button type="button" className="live-reset" disabled={busy} onClick={() => savedPin() ? void reset(savedPin()) : setAsking(true)}><RotateCcw size={16} aria-hidden="true" />{busy ? 'Resetting…' : 'Reset demo'}</button>
    {asking && <div className="modal-backdrop" role="presentation" onKeyDown={event => event.key === 'Escape' && close()} onMouseDown={event => event.target === event.currentTarget && close()}>
      <section className="modal live-modal" role="dialog" aria-modal="true" aria-label="Reset demo">
        <div className="modal-top"><div><h2>Reset demo</h2><span>Puts Asha’s bakery day back to the start and clears the power cut.</span></div><button type="button" className="icon-button soft" onClick={close} aria-label="Close dialog"><X size={18} /></button></div>
        <form onSubmit={event => { event.preventDefault(); if (pin) void reset(pin); else if (savedPin()) void reset(savedPin()); }}>
          {!savedPin() && <label className="form-field">Demo PIN<input type="password" autoComplete="off" autoFocus value={pin} onChange={event => setPin(event.target.value)} /></label>}
          {error && <p className="live-error" role="alert">{error}</p>}
          <div className="modal-actions"><button type="button" className="button secondary" onClick={close}>Cancel</button><button type="submit" className="button primary" disabled={busy || (!pin && !savedPin())}>{busy ? 'Resetting…' : 'Reset demo'}</button></div>
        </form>
      </section>
    </div>}
  </>;
}
