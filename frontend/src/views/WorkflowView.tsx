import { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { Zap, ListPlus, Search, Sparkles, Trash2 } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { EmptyState } from '../components/Feedback';
import { DependencyGraph } from '../features/workflow/DependencyGraph';
import { durationLabel, timeLabel } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';
import styles from './WorkflowView.module.css';

export function WorkflowView() {
  const { workflow, pending, runOptimize, removeTask } = useWorkspace();
  const { openTask } = useUi();
  const [query, setQuery] = useState('');
  const tasks = workflow.tasks.filter(t => t.title.toLowerCase().includes(query.trim().toLowerCase()));
  const titleOf = (id: string) => workflow.tasks.find(t => t.id === id)?.title ?? id;

  return <>
    <PageHeader title="Workflow" actions={<>
      <Button icon={<ListPlus size={16} aria-hidden />} onClick={openTask}>Add task</Button>
      <Button variant="primary" icon={<Sparkles size={16} aria-hidden />} loading={pending === 'optimize'} disabled={!!pending} onClick={() => runOptimize()}>Optimize</Button>
    </>}>
      The work in your day, what each piece waits for, and who or what it needs.
    </PageHeader>

    <div className={s.stack}>
      <Section title="Tasks" id="tasks-heading" aside={<label className={styles.search}><Search size={16} aria-hidden /><span className="visually-hidden">Find a task</span>
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Find a task" /></label>}>
        {workflow.tasks.length === 0 ? <EmptyState title="No tasks yet" action={<Button variant="primary" onClick={openTask}>Add your first task</Button>}>Add what needs doing today, such as baking, packing or calls, and say which ones need power.</EmptyState>
          : tasks.length === 0 ? <p className={s.muted}>No task matches “{query}”.</p>
          : <div className={styles.table} role="table" aria-label="Tasks">
            <div className={styles.headRow} role="row"><span role="columnheader">Task</span><span role="columnheader">Waits for</span><span role="columnheader">Length and deadline</span><span role="columnheader">Priority</span><span role="columnheader"><span className="visually-hidden">Actions</span></span></div>
            <AnimatePresence initial={false}>
              {tasks.map(task => <motion.div key={task.id} layout="position" role="row" className={styles.row}
                exit={{ opacity: 0 }} transition={{ duration: .2 }}>
                <span role="cell" className={styles.name}>
                  <b>{task.title}</b>
                  <span>{task.requires_electricity && <><Zap size={13} aria-hidden className={styles.bolt} />Needs power · </>}{task.resources.join(', ') || 'Anyone'}</span>
                </span>
                <span role="cell" className={styles.deps}>{task.dependencies.length ? task.dependencies.map(titleOf).join(', ') : <span className={styles.none}>Nothing</span>}</span>
                <span role="cell" className="num">{durationLabel(task.duration_minutes)}<small> by {timeLabel(task.deadline)}</small></span>
                <span role="cell"><span className={styles.priority}><span className="visually-hidden">Priority </span>{task.priority}<small> of 5</small></span></span>
                <span role="cell" className={styles.rowEnd}><Button size="sm" variant="ghost" icon={<Trash2 size={15} aria-hidden />} onClick={() => removeTask(task.id)} aria-label={`Remove ${task.title}`}>Remove</Button></span>
              </motion.div>)}
            </AnimatePresence>
          </div>}
        <p className={s.muted}>Removing a task keeps the tasks after it and only drops their link to it.</p>
      </Section>

      <Section title="What unlocks what" id="graph-heading">
        {workflow.tasks.length ? <DependencyGraph tasks={workflow.tasks} /> : <p className={s.muted}>Add tasks to see how they connect.</p>}
      </Section>
    </div>
  </>;
}
