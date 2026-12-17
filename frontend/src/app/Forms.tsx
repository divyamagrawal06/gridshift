import { useState } from 'react';
import { Zap, Check, Plus, Clock } from 'lucide-react';
import { Modal } from '../components/Modal';
import { Button } from '../components/Button';
import { checkpointFor } from '../workflow';
import type { Outage, Task } from '../types';
import styles from './Forms.module.css';

export function TaskForm({ open, tasks, horizonStart, onClose, onSave }: { open: boolean; tasks: Task[]; horizonStart: string; onClose: () => void; onSave: (task: Task) => void }) {
  const [title, setTitle] = useState('');
  const [duration, setDuration] = useState(60);
  const [priority, setPriority] = useState(3);
  const [electric, setElectric] = useState(false);
  const [dependency, setDependency] = useState('');
  const [resource, setResource] = useState('');
  const reset = () => { setTitle(''); setDuration(60); setPriority(3); setElectric(false); setDependency(''); };
  return <Modal open={open} onClose={onClose} title="Add a task" description="GridShift places it the next time you optimize.">
    <form className={styles.form} onSubmit={e => {
      e.preventDefault(); if (!title.trim()) return;
      onSave({ id: `task-${Date.now()}`, title: title.trim(), duration_minutes: duration, dependencies: dependency ? [dependency] : [], deadline: new Date(new Date(horizonStart).getTime() + 8 * 3600_000).toISOString(), priority, resources: resource ? [resource] : [], requires_electricity: electric, checkpoint_minutes: checkpointFor(duration), completed_minutes: 0 });
      reset();
    }}>
      <label className={styles.field}><span>Task name</span><input autoFocus value={title} onChange={e => setTitle(e.target.value)} placeholder="e.g. Pack evening orders" required /></label>
      <div className={styles.row}>
        <label className={styles.field}><span>Time needed (minutes)</span><input type="number" min="15" max="1440" step="15" value={duration} onChange={e => setDuration(Number(e.target.value))} /></label>
        <label className={styles.field}><span>Priority</span><select value={priority} onChange={e => setPriority(Number(e.target.value))}>{[1, 2, 3, 4, 5].map(v => <option key={v} value={v}>{v} · {v === 5 ? 'Urgent' : v === 1 ? 'Low' : 'Normal'}</option>)}</select></label>
      </div>
      <label className={styles.field}><span>Needs to happen after</span><select value={dependency} onChange={e => setDependency(e.target.value)}><option value="">Nothing, it can start any time</option>{tasks.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}</select></label>
      <label className={styles.field}><span>Person or equipment</span><input value={resource} onChange={e => setResource(e.target.value)} placeholder="Optional, e.g. Owner or Machine 1" /></label>
      <label className={styles.toggle}>
        <input type="checkbox" role="switch" checked={electric} onChange={e => setElectric(e.target.checked)} />
        <span className={styles.knob} aria-hidden />
        <span><Zap size={15} aria-hidden /> Needs electricity while it runs</span>
      </label>
      <div className={styles.actions}><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" icon={<Plus size={16} aria-hidden />}>Add task</Button></div>
    </form>
  </Modal>;
}

export function OutageForm({ open, horizonStart, onClose, onSave }: { open: boolean; horizonStart: string; onClose: () => void; onSave: (outage: Outage) => void }) {
  const istDate = new Date(new Date(horizonStart).getTime() + 330 * 60_000).toISOString().slice(0, 10);
  const [date, setDate] = useState(istDate);
  const [from, setFrom] = useState('10:00');
  const [to, setTo] = useState('11:00');
  const [status, setStatus] = useState<'planned' | 'confirmed'>('confirmed');
  const [scope, setScope] = useState('Local supply');
  return <Modal open={open} onClose={onClose} title="Add an outage window" description="Times are India Standard Time.">
    <form className={styles.form} onSubmit={e => {
      e.preventDefault();
      const startDate = new Date(`${date}T${from}:00+05:30`); const endDate = new Date(`${date}T${to}:00+05:30`);
      if (endDate <= startDate) endDate.setDate(endDate.getDate() + 1);
      onSave({ id: `outage-${Date.now()}`, start: startDate.toISOString(), end: endDate.toISOString(), status, scope: scope || 'Local supply', source: 'Manual household entry', reason: status === 'confirmed' ? 'Confirmed interruption' : 'Planned maintenance' });
    }}>
      <fieldset className={styles.choice}>
        <legend>What do you know about it?</legend>
        <label data-checked={status === 'confirmed'}><input type="radio" name="status" checked={status === 'confirmed'} onChange={() => setStatus('confirmed')} /><b>Power will be off</b><span>No power work is planned in it.</span></label>
        <label data-checked={status === 'planned'}><input type="radio" name="status" checked={status === 'planned'} onChange={() => setStatus('planned')} /><b>It might go off</b><span>Power work avoids it, unless a deadline needs it.</span></label>
      </fieldset>
      <label className={styles.field}><span>Date</span><input type="date" value={date} onChange={e => setDate(e.target.value)} required /></label>
      <div className={styles.row}>
        <label className={styles.field}><span>Starts</span><input type="time" value={from} onChange={e => setFrom(e.target.value)} required /></label>
        <label className={styles.field}><span>Ends</span><input type="time" value={to} onChange={e => setTo(e.target.value)} required /></label>
      </div>
      <label className={styles.field}><span>Area or connection</span><input value={scope} onChange={e => setScope(e.target.value)} placeholder="e.g. Ward 12, home connection" /></label>
      <div className={styles.actions}><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" icon={<Check size={16} aria-hidden />}>Save window</Button></div>
    </form>
  </Modal>;
}

/** When the working day starts and how long it runs. Times are India Standard Time. */
export function DayForm({ open, horizonStart, hours, onClose, onSave }: { open: boolean; horizonStart: string; hours: number; onClose: () => void; onSave: (start: string, hours: number) => void }) {
  const ist = new Date(new Date(horizonStart).getTime() + 330 * 60_000).toISOString();
  const [date, setDate] = useState(ist.slice(0, 10));
  const [from, setFrom] = useState(ist.slice(11, 16));
  const [length, setLength] = useState(hours);
  const end = new Date(new Date(`${date}T${from}:00+05:30`).getTime() + length * 3600_000 + 330 * 60_000).toISOString().slice(11, 16);
  return <Modal open={open} onClose={onClose} title="Your working day" description="GridShift plans tasks between these times.">
    <form className={styles.form} onSubmit={e => { e.preventDefault(); onSave(new Date(`${date}T${from}:00+05:30`).toISOString().replace('.000Z', 'Z'), length); }}>
      <label className={styles.field}><span>Date</span><input type="date" value={date} onChange={e => setDate(e.target.value)} required /></label>
      <div className={styles.row}>
        <label className={styles.field}><span>Starts at</span><input type="time" step="900" value={from} onChange={e => setFrom(e.target.value)} required /></label>
        <label className={styles.field}><span>Hours</span><select value={length} onChange={e => setLength(Number(e.target.value))}>{Array.from({ length: 21 }, (_, i) => i + 4).map(h => <option key={h} value={h}>{h} hours</option>)}</select></label>
      </div>
      <p className={styles.dayEnd}><Clock size={16} aria-hidden /> Ends at {end}</p>
      <div className={styles.actions}><Button type="button" variant="ghost" onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" icon={<Check size={16} aria-hidden />}>Save and replan</Button></div>
    </form>
  </Modal>;
}
