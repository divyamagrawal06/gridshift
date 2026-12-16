import { Activity, CalendarPlus, Clock3, Sparkles } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { EmptyState, Skeleton } from '../components/Feedback';
import { Timeline } from '../features/schedule/Timeline';
import BackupCard from '../BackupCard';
import { dateLabel, timeLabel } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';

export function ScheduleView() {
  const { workflow, schedule, pending, runOptimize, simulateOutage, restored, backupPlan, setBackupPlan } = useWorkspace();
  // With a recommended backup run, the timeline previews that plan; the saved schedule is unchanged (as on main).
  const backupRun = backupPlan?.window ? backupPlan : null;
  const shown = backupRun ? backupRun.schedule_with_backup : schedule;
  const { openOutage } = useUi();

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
      <Section title={schedule ? (backupRun ? 'Plan with backup power' : 'Plan') : 'Preview'} id="timeline-heading">
        {pending && <div className={s.loadingBar} role="progressbar" aria-label={pending === 'reschedule' ? 'Replanning around the outage' : 'Planning'} />}
        {!restored ? <div className={s.stack}>{[0, 1, 2, 3, 4].map(i => <Skeleton key={i} height={40} />)}</div>
          : <div aria-busy={!!pending}><Timeline workflow={workflow} schedule={shown} backup={backupRun ? { start: backupRun.window!.start, end: backupRun.window!.end, label: backupRun.backup.label } : null} /></div>}
        {!schedule && restored && <EmptyState icon={<Clock3 size={20} />} title="No plan yet"
          action={<Button variant="primary" loading={pending === 'optimize'} onClick={() => runOptimize()}>Optimize now</Button>}>
          Optimize to give each task a time, around its order, deadlines and any power cuts.
        </EmptyState>}
      </Section>

    </div>
  </>;
}
