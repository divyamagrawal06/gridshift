import { useMemo } from 'react';
import { useSmoothNavigate } from '../lib/viewTransition';
import { motion, useReducedMotion } from 'motion/react';
import { Activity, CalendarPlus, ListTodo, Sparkles, Zap, ZapOff } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { CountUp, Skeleton } from '../components/Feedback';
import { Timeline } from '../features/schedule/Timeline';
import { DayArches } from '../features/schedule/DayArches';
import { HourChart } from '../features/data/HourChart';
import { dateLabel, timeLabel } from '../lib/format';
import { Section, pageStyles as s } from './Page';

let staggerPlayed = false;

export function OverviewView() {
  const { workflow, schedule, historicalStatus, pending, runOptimize, simulateOutage, confirmOutage, startOver, restored } = useWorkspace();
  const { openOutage, openDay } = useUi();
  const reduced = useReducedMotion();
  const go = useSmoothNavigate();
  const stagger = !staggerPlayed && !reduced;
  staggerPlayed = true;
  const index = useMemo(() => Array.from({ length: 24 }, (_, h) => Number(workflow.historical_hourly_risk[h] ?? 0)), [workflow.historical_hourly_risk]);
  const placed = schedule?.placements.filter(p => p.status === 'scheduled' && p.reason !== 'Completed').length ?? 0;
  const nextUp = useMemo(() => {
    if (!schedule) return null;
    const now = Date.now();
    const upcoming = schedule.placements.filter(p => p.status === 'scheduled' && p.reason !== 'Completed' && p.end && new Date(p.end).getTime() > now)
      .sort((a, b) => new Date(a.start).getTime() - new Date(b.start).getTime())[0];
    const task = upcoming && workflow.tasks.find(t => t.id === upcoming.task_id);
    return task && upcoming ? { task, start: upcoming.start, end: upcoming.end } : null;
  }, [schedule, workflow.tasks]);
  const metrics = [
    { label: 'Tasks today', value: workflow.tasks.length, note: schedule ? `${placed} planned` : '', icon: ListTodo, tone: 'ink' },
    { label: 'Need power', value: workflow.tasks.filter(t => t.requires_electricity).length, note: '', icon: Zap, tone: 'gold' },
    { label: 'Power cuts', value: workflow.outages.filter(o => o.status !== 'historical').length, note: '', icon: ZapOff, tone: 'night' },
  ];

  return <>
    <section className={s.hero} aria-labelledby="today-heading">
      <div className={s.heroTop}>
        <div className={s.heroText}>
          <button type="button" className={s.eyebrow} onClick={openDay} title="Change when your day starts and ends">{dateLabel(workflow.horizon_start)} · from {timeLabel(workflow.horizon_start)} for {workflow.horizon_hours} hours ✎</button>
          <h1 id="today-heading">Plan around the power you have.</h1>
          {nextUp ? <p className={s.nextUp}><span>Next up</span><b>{nextUp.task.title}</b>{timeLabel(nextUp.start)} – {timeLabel(nextUp.end)}</p>
            : <p className={s.heroNote}>{schedule ? 'Everything in today’s plan is done.' : 'Optimize to give every task a time that works around power cuts.'}</p>}
        </div>
        <div className={s.heroActions}>
          <Button variant="primary" className={s.heroPrimary} icon={<Sparkles size={16} aria-hidden />} loading={pending === 'optimize'} disabled={!!pending} onClick={() => runOptimize()}>{schedule ? 'Re-optimize' : 'Optimize my day'}</Button>
          <Button className={s.heroSecondary} icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Add a cut</Button>
        </div>
      </div>
      <dl className={s.heroStats}>{metrics.map((m, i) => <motion.div key={m.label}
        initial={stagger ? { opacity: 0, y: 6 } : false} animate={{ opacity: 1, y: 0 }} transition={{ duration: .24, delay: stagger ? i * .05 : 0, ease: [.2, .8, .2, 1] }}>
        <span className={s.statIcon} data-tone={m.tone} aria-hidden><m.icon size={20} /></span><dt>{m.label}</dt><dd>{!restored ? <Skeleton height={36} width={72} /> : <CountUp id={m.label} value={m.value} />}</dd>{m.note && <dd className={s.heroStatNote}>{m.note}</dd>}
      </motion.div>)}</dl>
    </section>

    <div className={s.archBand}>{restored ? <DayArches workflow={workflow} schedule={schedule} /> : <Skeleton height={56} />}</div>

    <div className={s.stack}>
      <Section title={schedule ? 'The plan' : 'Your day, before planning'} id="plan-heading"
        aside={<span className={s.heroActions}>{workflow.tasks.some(t => t.completed_minutes > 0) && <Button variant="ghost" size="sm" disabled={!!pending} onClick={startOver}>Start over</Button>}<a href="/app/schedule" onClick={go('/app/schedule')} className={s.muted}>Open schedule</a></span>}>
        {pending && <div className={s.loadingBar} role="progressbar" aria-label={pending === 'reschedule' ? 'Replanning' : 'Planning'} />}
        {restored ? <Timeline workflow={workflow} schedule={schedule} onConfirmCut={pending ? undefined : confirmOutage} /> : <div className={s.stack}>{[0, 1, 2, 3].map(i => <Skeleton key={i} height={40} />)}</div>}
        {!schedule && <p className={s.muted}>Optimize to give each task a time, around its order, deadlines and any power cuts.</p>}
      </Section>

      <div className={s.split}>
        <Section title="When cuts usually start" id="hours-heading"
          aside={<a href="/app/data" onClick={go('/app/data')} className={s.muted}>See data</a>}>
          {historicalStatus === 'loading' ? <Skeleton height={120} /> : historicalStatus === 'missing'
            ? <p className={s.muted}>Connect once to load past outages.</p>
            : <HourChart index={index} />}
        </Section>
        <Section title="Try a power cut" id="sim-heading">
          <div className={s.simVisual} aria-hidden>
            <span data-k="power" /><span data-k="power" /><span data-k="cut"><ZapOff size={14} /></span><span data-k="free" /><span data-k="power" />
          </div>
          <p className={s.muted}>Drop a 2-hour cut into the day and watch the plan move.</p>
          <div><Button icon={<Activity size={16} aria-hidden />} loading={pending === 'reschedule'} disabled={!!pending} onClick={simulateOutage}>Simulate a cut</Button></div>
        </Section>
      </div>
    </div>
  </>;
}
