import { Activity, Equal } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { Button } from '../components/Button';
import { EmptyState, Skeleton } from '../components/Feedback';
import { PolicyCharts, PolicyTable } from '../features/evaluation/PolicyCharts';
import { PageHeader, Section, pageStyles as s } from './Page';

export function EvaluationView() {
  const { workflow, evaluation, pending, runEvaluation, apiStatus } = useWorkspace();

  return <>
    <PageHeader title="Evaluation" actions={<Button variant="primary" icon={<Activity size={16} aria-hidden />} loading={pending === 'evaluate'} onClick={runEvaluation}>{evaluation ? 'Run again' : 'Run comparison'}</Button>}>
      GridShift against three simpler ways to run the same day.
    </PageHeader>

    {pending === 'evaluate' && !evaluation ? <Section title="Running the comparison" id="eval-loading"><div className={s.stack}>{[0, 1, 2].map(i => <Skeleton key={i} height={96} />)}</div></Section>
      : evaluation ? <div className={s.stack} aria-busy={pending === 'evaluate'}>
        <Section title="Same tasks, same outages" id="eval-heading">
          {(['lost_work_minutes', 'idle_minutes', 'deadline_violations', 'completed_tasks'] as const).every(k => evaluation.policies.every(p => p[k] === evaluation.policies[0][k]))
            && <div className={s.tie}><span aria-hidden><Equal size={22} /></span><div><b>All four plans come out the same today.</b><p>The power cuts leave no room for a better order. GridShift pulls ahead on days with shorter or scattered cuts.</p></div></div>}
          <PolicyCharts evaluation={evaluation} />
        </Section>
        <details className={s.more}><summary>See the numbers</summary><PolicyTable evaluation={evaluation} total={workflow.tasks.length} /></details>
      </div>
      : <EmptyState icon={<Activity size={20} />} title={apiStatus === 'offline' ? 'The comparison needs the scheduler' : 'Compare four ways to run the day'}
        action={<Button variant="primary" loading={pending === 'evaluate'} onClick={runEvaluation}>Run comparison</Button>}>
        {apiStatus === 'offline' ? 'You’re offline. Run it when you’re back online.'
          : 'Same tasks, same power cuts, four plans. See which loses the least work.'}
      </EmptyState>}
  </>;
}
