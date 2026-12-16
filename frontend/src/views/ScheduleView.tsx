import { Activity, CalendarPlus, Clock3, Sparkles } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { EmptyState, Skeleton } from '../components/Feedback';
import { Swatch } from '../components/Status';
import { Timeline } from '../features/schedule/Timeline';
import BackupCard from '../BackupCard';
import { dateLabel, durationLabel, timeLabel } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';
import styles from './ScheduleView.module.css';

export function ScheduleView() {
  const { workflow, schedule, pending, runOptimize, simulateOutage, restored, backupPlan, setBackupPlan } = useWorkspace();
  // With a recommended backup run, the timeline previews that plan; the saved schedule is unchanged (as on main).
  const backupRun = backupPlan?.window ? backupPlan : null;
  const shown = backupRun ? backupRun.schedule_with_backup : schedule;
  const { openOutage, openHowWeKnow } = useUi();
  const electric = workflow.tasks.filter(t => t.requires_electricity);
  const unplaced = schedule?.placements.filter(p => p.status === 'unscheduled') ?? [];

  return <>
    <PageHeader title="Schedule" actions={<>
      <Button icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Add outage</Button>
      <Button icon={<Activity size={16} aria-hidden />} loading={pending === 'reschedule'} disabled={!!pending} onClick={simulateOutage}>Simulate outage</Button>
      <Button variant="primary" icon={<Sparkles size={16} aria-hidden />} loading={pending === 'optimize'} disabled={!!pending} onClick={() => runOptimize()}>{schedule ? 'Re-optimize' : 'Optimize'}</Button>
    </>}>
      {dateLabel(workflow.horizon_start)}, {timeLabel(workflow.horizon_start)} for {workflow.horizon_hours} hours. Times are India Standard Time.
    </PageHeader>

    <div className={s.stack}>
      <div className="legacy-ui"><BackupCard workflow={workflow} plan={backupPlan} onPlan={setBackupPlan} onAddOutage={openOutage} /></div>
      <Section title={schedule ? (backupRun ? 'Plan with backup power' : 'Plan') : 'Preview'} id="timeline-heading" aside={<ul className={styles.legend} aria-label="Legend">
        <li><Swatch kind="power" />Needs power</li><li><Swatch kind="flexible" />No power needed</li>
        <li><Swatch kind="confirmed" />Confirmed outage</li><li><Swatch kind="planned" />Planned outage</li>
        <li><Swatch kind="unknown" />Supply unknown <button type="button" className={s.linkButton} onClick={openHowWeKnow}>Why?</button></li>
      </ul>}>
        {pending && <div className={s.loadingBar} role="progressbar" aria-label={pending === 'reschedule' ? 'Replanning around the outage' : 'Planning'} />}
        {!restored ? <div className={s.stack}>{[0, 1, 2, 3, 4].map(i => <Skeleton key={i} height={40} />)}</div>
          : <div aria-busy={!!pending}><Timeline workflow={workflow} schedule={shown} backup={backupRun ? { start: backupRun.window!.start, end: backupRun.window!.end, label: backupRun.backup.label } : null} /></div>}
        {!schedule && restored && <EmptyState icon={<Clock3 size={20} />} title="No plan yet"
          action={<Button variant="primary" loading={pending === 'optimize'} onClick={() => runOptimize()}>Optimize now</Button>}>
          The dashed bars are your tasks at their full length. Optimizing places them around dependencies, shared people and equipment, deadlines and any outage windows.
        </EmptyState>}
      </Section>

      <div className={s.split}>
        <Section title="If the power goes mid-task" id="checkpoint-heading">
          <p className={s.muted}>Power tasks save progress at each checkpoint. A cut keeps finished checkpoints and replays only the unsaved part after power returns.</p>
          {electric.length ? <ul className={styles.list}>{electric.map(t => <li key={t.id}>
            <b>{t.title}</b>
            <span className="num">checkpoint every {durationLabel(t.checkpoint_minutes)}{t.completed_minutes ? ` · ${durationLabel(t.completed_minutes)} of ${durationLabel(t.duration_minutes)} kept` : ''}</span>
          </li>)}</ul> : <p className={s.muted}>No task needs power.</p>}
        </Section>
        <Section title="Not placed" id="unplaced-heading" aside={schedule && <span className={s.muted}>{unplaced.length ? `${unplaced.length} task${unplaced.length > 1 ? 's' : ''}` : 'Everything fits'}</span>}>
          {!schedule ? <p className={s.muted}>Optimize to see whether everything fits in the day.</p>
            : unplaced.length ? <ul className={styles.list}>{unplaced.map(p => <li key={p.task_id}><b>{workflow.tasks.find(t => t.id === p.task_id)?.title ?? p.task_id}</b><span>{p.reason}</span></li>)}</ul>
            : <p className={s.muted}>Every task has a slot within the {workflow.horizon_hours}-hour day.</p>}
        </Section>
      </div>
    </div>
  </>;
}
