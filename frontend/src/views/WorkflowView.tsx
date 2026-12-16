import { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Clock, Circle, Zap, ListPlus, Search, Sparkles, Trash2 } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { EmptyState } from '../components/Feedback';
import { DependencyGraph } from '../features/workflow/DependencyGraph';
import { durationLabel, timeLabel } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';
import styles from './WorkflowView.module.css';

export function WorkflowView() {
  const { workflow, pending, runOptimize, removeTask, setDependencies } = useWorkspace();
  const { openTask } = useUi();
  const [query, setQuery] = useState('');
  const tasks = workflow.tasks.filter(t => t.title.toLowerCase().includes(query.trim().toLowerCase()));
  const longest = Math.max(60, ...workflow.tasks.map(t => t.duration_minutes));

  return <>
    <PageHeader title="Workflow" actions={<>
      <Button icon={<ListPlus size={16} aria-hidden />} onClick={openTask}>Add task</Button>
      <Button variant="primary" icon={<Sparkles size={16} aria-hidden />} loading={pending === 'optimize'} disabled={!!pending} onClick={() => runOptimize()}>Optimize</Button>
    </>} />

    <div className={s.stack}>
      <Section title="Tasks" id="tasks-heading" aside={<label className={styles.search}><Search size={16} aria-hidden /><span className="visually-hidden">Find a task</span>
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Find a task" /></label>}>
        {workflow.tasks.length === 0 ? <EmptyState title="No tasks yet" action={<Button variant="primary" onClick={openTask}>Add your first task</Button>}>Add what needs doing today.</EmptyState>
          : tasks.length === 0 ? <p className={s.muted}>No task matches “{query}”.</p>
          : <ul className={styles.list} aria-label="Tasks">
            <AnimatePresence initial={false}>
              {tasks.map(task => <motion.li key={task.id} layout="position" className={styles.task}
                exit={{ opacity: 0, x: -12 }} transition={{ duration: .2 }}>
                <span className={styles.kind} data-power={task.requires_electricity} title={task.requires_electricity ? 'Needs power' : 'No power needed'}>
                  {task.requires_electricity ? <Zap size={18} aria-hidden /> : <Circle size={16} aria-hidden />}
                  <span className="visually-hidden">{task.requires_electricity ? 'Needs power' : 'No power needed'}</span>
                </span>
                <b className={styles.title}>{task.title}</b>
                <span className={styles.length} title="How long it takes">
                  <span className={styles.bar} data-power={task.requires_electricity}><i style={{ width: `${Math.max(8, task.duration_minutes / longest * 100)}%` }} /></span>
                  <span className="num">{durationLabel(task.duration_minutes)}</span>
                </span>
                <span className={styles.deadline} title="Deadline"><Clock size={15} aria-hidden /><span className="visually-hidden">Due </span>{timeLabel(task.deadline)}</span>
                <span className={styles.priority} title={`Priority ${task.priority} of 5`} aria-label={`Priority ${task.priority} of 5`} role="img">
                  {[1, 2, 3, 4, 5].map(n => <i key={n} data-on={n <= task.priority} />)}
                </span>
                <button type="button" className={styles.remove} onClick={() => removeTask(task.id)} aria-label={`Remove ${task.title}`} title="Remove"><Trash2 size={16} aria-hidden /></button>
              </motion.li>)}
            </AnimatePresence>
          </ul>}
      </Section>

      <Section title="Order of work" id="graph-heading">
        {workflow.tasks.length ? <DependencyGraph tasks={workflow.tasks} onChange={setDependencies} /> : <p className={s.muted}>Add tasks to link them here.</p>}
      </Section>
    </div>
  </>;
}
