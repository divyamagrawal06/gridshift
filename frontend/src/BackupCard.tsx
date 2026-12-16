import { useEffect, useRef, useState } from 'react';
import { BatteryCharging, Check, Info, Plus } from 'lucide-react';
import { backupPlan } from './api';
import type { BackupPlan, Workflow } from './types';

const STORAGE_KEY = 'gridshift-backup-source';
type SourceForm = { label: string; cost: string; maxRuntime: string };

const timeLabel = (value: string) => new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(value));
const rupees = (value: number) => `₹${value.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
const minutesLabel = (minutes: number) => minutes >= 60 ? `${Math.floor(minutes / 60)}h${minutes % 60 ? ` ${minutes % 60}m` : ''}` : `${minutes} min`;
const deadlines = (count: number) => `${count} deadline${count === 1 ? '' : 's'}`;

function loadSource(): SourceForm {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null');
    if (saved && ['label', 'cost', 'maxRuntime'].every(key => typeof saved[key] === 'string')) return saved;
  } catch { /* Start with an empty form. */ }
  return { label: 'Generator', cost: '', maxRuntime: '' };
}

function errorText(error: unknown): string {
  if (error instanceof TypeError) return 'Could not reach GridShift. Check your connection and try again. Your plan is still saved here.';
  if (error instanceof DOMException) return 'This took too long. Please try again.';
  return 'GridShift could not work out a backup plan. Check the values above and try again.';
}

export default function BackupCard({ workflow, plan, onPlan, onAddOutage }: { workflow: Workflow; plan: BackupPlan | null; onPlan: (plan: BackupPlan | null) => void; onAddOutage: () => void }) {
  const [source, setSource] = useState(loadSource);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const request = useRef(0);
  const hasCut = workflow.outages.some(outage => outage.status !== 'historical');

  // An answer for an older workflow must not appear next to the current one.
  useEffect(() => { setLoading(false); setError(''); return () => { request.current += 1; }; }, [workflow]);

  const change = (field: keyof SourceForm, value: string) => {
    request.current += 1;
    setLoading(false); setError(''); onPlan(null);
    const next = { ...source, [field]: value };
    setSource(next);
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(next)); } catch { /* The form still works without storage. */ }
  };
  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    const current = ++request.current;
    setLoading(true); setError(''); onPlan(null);
    try {
      const result = await backupPlan(workflow, { label: source.label.trim(), cost_per_hour_inr: Number(source.cost), max_runtime_minutes: Number(source.maxRuntime) });
      if (current === request.current) onPlan(result);
    } catch (reason) {
      if (current === request.current) setError(errorText(reason));
    } finally {
      if (current === request.current) setLoading(false);
    }
  };

  return <section className="panel backup-card" aria-label="Backup power">
    <div className="panel-header"><div><span className="section-kicker">BACKUP POWER</span><h2>What is the shortest run that saves your deadlines?</h2></div><BatteryCharging size={19} /></div>
    {!hasCut ? <div className="backup-empty"><span>Add a power cut first. GridShift will then check whether backup power is worth running.</span><button className="button secondary" type="button" onClick={onAddOutage}><Plus size={15} />Add power cut</button></div> : <>
      <form className="backup-form" onSubmit={submit}>
        <label className="form-field">Source<input value={source.label} onChange={e => change('label', e.target.value)} maxLength={40} pattern=".*\S.*" required /></label>
        <label className="form-field">Cost per hour (₹)<input type="number" inputMode="decimal" min="0" max="100000" step="any" value={source.cost} onChange={e => change('cost', e.target.value)} placeholder="Your fuel cost" required /></label>
        <label className="form-field">Longest run (minutes)<input type="number" inputMode="numeric" min="15" max="1440" step="1" value={source.maxRuntime} onChange={e => change('maxRuntime', e.target.value)} placeholder="Fuel or battery limit" required /></label>
        <button className="button primary" type="submit" disabled={loading}><BatteryCharging size={16} />{loading ? 'Working it out…' : 'Find shortest run'}</button>
      </form>
      <div aria-live="polite">
        {loading && <p className="backup-note">Checking which work the cut puts at risk. This can take a few seconds.</p>}
        {error && <p className="backup-note backup-error" role="alert">{error}</p>}
        {plan && <BackupAnswer plan={plan} workflow={workflow} />}
      </div>
    </>}
  </section>;
}

function BackupAnswer({ plan, workflow }: { plan: BackupPlan; workflow: Workflow }) {
  const title = (id: string) => workflow.tasks.find(task => task.id === id)?.title ?? id;
  const names = (ids: string[]) => ids.map(title).join(', ');
  const { late_task_ids: late, unscheduled_task_ids: unscheduled } = plan.at_risk_with_backup;
  const full = plan.full_cut;
  const atRisk = <div className="backup-risk">{late.length + unscheduled.length === 0 ? <span><Check size={13} />All work finishes on time with this plan.</span> : <>
    {late.length > 0 && <span><b>Still late:</b> {names(late)}</span>}
    {unscheduled.length > 0 && <span><b>Does not fit today:</b> {names(unscheduled)}</span>}
    {plan.newly_at_risk_task_ids.length > 0 && <span><b>Moved past its deadline to save the rest:</b> {names(plan.newly_at_risk_task_ids)}</span>}
  </>}</div>;

  if (!plan.window) {
    const [heading, text] = plan.outcome === 'no_outage' ? ['No power cut in this plan', 'The cuts you added fall outside today’s planning window.']
      : plan.outcome === 'nothing_at_risk' ? ['No backup needed', 'Your work can be arranged around the cut, so running backup would only add cost.']
      : plan.proven_optimal ? [`Don’t run the ${plan.backup.label}`, `No single run of up to ${minutesLabel(plan.backup.max_runtime_minutes)} would save a deadline.`]
      : ['No useful run found', 'The search hit its time limit, so a helpful run may still exist.'];
    return <div className="backup-answer"><h3>{heading}</h3><p className="backup-note">{text}</p>{plan.outcome !== 'nothing_at_risk' && atRisk}</div>;
  }
  return <div className="backup-answer">
    <h3>Run the {plan.backup.label} {timeLabel(plan.window.start)} to {timeLabel(plan.window.end)}</h3>
    <div className="backup-stats">
      <div><b>{rupees(plan.cost_inr)}</b><span>for {minutesLabel(plan.runtime_minutes)}</span></div>
      <div><b>{deadlines(plan.saved_task_ids.length)} saved</b><span>{names(plan.saved_task_ids)}</span></div>
      {full && <div className="backup-compare"><b>{rupees(full.cost_inr)}</b><span>{full.limited_by_max_runtime ? `if run to its ${minutesLabel(full.runtime_minutes)} limit` : `if run for the whole cut, ${minutesLabel(full.runtime_minutes)}`}</span></div>}
    </div>
    {atRisk}
    <p className="backup-note"><Info size={13} />{plan.proven_optimal ? 'Shortest run that saves this much work, in 15-minute steps. The timeline below shows the plan with backup.' : 'The search hit its time limit, so a shorter or better run may exist. The timeline below shows the plan with backup.'}</p>
  </div>;
}
