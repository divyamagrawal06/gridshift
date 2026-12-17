import { Activity, BatteryCharging, CalendarPlus, Clock3, Pencil, RotateCcw, Sparkles } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { EmptyState, Skeleton } from '../components/Feedback';
import { Timeline } from '../features/schedule/Timeline';
import BackupCard from '../BackupCard';
import { dateLabel, timeLabel } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';

export function ScheduleView() {
  const { workflow, schedule, pending, runOptimize, simulateOutage, confirmOutage, startOver, restored, backupPlan, setBackupPlan } = useWorkspace();
  // With a recommended backup run, the timeline previews that plan; the saved schedule is unchanged (as on main).
  const backupRun = backupPlan?.window ? backupPlan : null;
  const shown = backupRun ? backupRun.schedule_with_backup : schedule;
  const { openOutage, openDay } = useUi();
  // Replanning around a cut records the work finished before it; those tasks show as done.
  const doneCount = workflow.tasks.filter(t => t.completed_minutes > 0).length;
  const end = new Date(new Date(workflow.horizon_start).getTime() + workflow.horizon_hours * 3600_000).toISOString();

  return <>
    <PageHeader title="Schedule" actions={<>
      <Button icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Add a cut</Button>
      <Button icon={<Activity size={16} aria-hidden />} loading={pending === 'reschedule'} disabled={!!pending} onClick={simulateOutage}>Simulate a cut</Button>
      <Button icon={<BatteryCharging size={16} aria-hidden />} onClick={() => document.getElementById('backup')?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>Backup power</Button>
      <Button variant="primary" icon={<Sparkles size={16} aria-hidden />} loading={pending === 'optimize'} disabled={!!pending} onClick={() => runOptimize()}>{schedule ? 'Re-optimize' : 'Optimize'}</Button>
    </>}>
      <button type="button" className={s.dayChip} onClick={openDay} title="Change when your day starts and ends"><Clock3 size={16} aria-hidden />{dateLabel(workflow.horizon_start)} · {timeLabel(workflow.horizon_start)} – {timeLabel(end)}<Pencil size={14} aria-hidden /></button>
    </PageHeader>

    <div className={s.stack}>
      <Section title={schedule ? (backupRun ? 'Plan with backup power' : 'Plan') : 'Preview'} id="timeline-heading"
        aside={doneCount > 0 ? <Button variant="ghost" icon={<RotateCcw size={16} aria-hidden />} disabled={!!pending} onClick={startOver}>{`${doneCount} marked done · Start over`}</Button> : undefined}>
        {pending && <div className={s.loadingBar} role="progressbar" aria-label={pending === 'reschedule' ? 'Replanning around the outage' : 'Planning'} />}
        {!restored ? <div className={s.stack}>{[0, 1, 2, 3, 4].map(i => <Skeleton key={i} height={40} />)}</div>
          : <div aria-busy={!!pending}><Timeline workflow={workflow} schedule={shown} onConfirmCut={pending ? undefined : confirmOutage} backup={backupRun ? { start: backupRun.window!.start, end: backupRun.window!.end, label: backupRun.backup.label } : null} /></div>}
        {!schedule && restored && <EmptyState icon={<Clock3 size={20} />} title="No plan yet"
          action={<Button variant="primary" loading={pending === 'optimize'} onClick={() => runOptimize()}>Optimize now</Button>}>
          One tap gives every task a time.
        </EmptyState>}
      </Section>
      <div className="legacy-ui" id="backup"><BackupCard workflow={workflow} plan={backupPlan} onPlan={setBackupPlan} onAddOutage={openOutage} /></div>
    </div>
  </>;
}
