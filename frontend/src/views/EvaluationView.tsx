import { Activity } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { Button } from '../components/Button';
import { EmptyState, Skeleton } from '../components/Feedback';
import { PolicyCharts, PolicyTable } from '../features/evaluation/PolicyCharts';
import { PageHeader, Section, pageStyles as s } from './Page';

export function EvaluationView() {
  const { workflow, evaluation, pending, runEvaluation, apiStatus } = useWorkspace();

  return <>
    <PageHeader title="Evaluation" actions={<Button variant="primary" icon={<Activity size={16} aria-hidden />} loading={pending === 'evaluate'} onClick={runEvaluation}>{evaluation ? 'Run again' : 'Run comparison'}</Button>}>
      How GridShift’s plan holds up against three simpler ways of ordering the same day, when the same outages happen.
    </PageHeader>

    {pending === 'evaluate' && !evaluation ? <Section title="Running the comparison" id="eval-loading"><div className={s.stack}>{[0, 1, 2].map(i => <Skeleton key={i} height={96} />)}</div></Section>
      : evaluation ? <div className={s.stack} aria-busy={pending === 'evaluate'}>
        <Section title="Same tasks, same outages" id="eval-heading">
          <PolicyCharts evaluation={evaluation} />
          <p className={s.muted}>{evaluation.policies.every(p => p.completed_tasks === evaluation.policies[0].completed_tasks) ? `Every policy completed ${evaluation.policies[0].completed_tasks} of ${workflow.tasks.length} tasks.` : `Completed tasks: ${evaluation.policies.map(p => `${p.policy === 'GridShift CP-SAT' ? 'GridShift' : p.policy} ${p.completed_tasks}`).join(', ')} of ${workflow.tasks.length}.`}</p>
        </Section>
        <Section title="The numbers" id="eval-table"><PolicyTable evaluation={evaluation} total={workflow.tasks.length} /></Section>
      </div>
      : <EmptyState icon={<Activity size={20} />} title={apiStatus === 'offline' ? 'The comparison needs the scheduler' : 'Compare four ways to run the day'}
        action={<Button variant="primary" loading={pending === 'evaluate'} onClick={runEvaluation}>Run comparison</Button>}>
        {apiStatus === 'offline' ? 'You’re offline. Your workflow is saved on this device; run the comparison when you’re back online.'
          : 'GridShift, first-in-first-out, earliest deadline first, and a greedy power-aware order each plan the same tasks. The simulator then plays the outages and counts lost work, waiting and missed deadlines.'}
      </EmptyState>}
  </>;
}
