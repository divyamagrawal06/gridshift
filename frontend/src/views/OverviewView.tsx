import { useMemo } from 'react';
import { useSmoothNavigate } from '../lib/viewTransition';
import { motion, useReducedMotion } from 'motion/react';
import { Activity, CalendarPlus, Sparkles } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { CountUp, Skeleton } from '../components/Feedback';
import { StatusLabel } from '../components/Status';
import { Timeline } from '../features/schedule/Timeline';
import { DayArches } from '../features/schedule/DayArches';
import { HourChart } from '../features/data/HourChart';
import { dateLabel, timeLabel } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';

let staggerPlayed = false;

export function OverviewView() {
  const { workflow, schedule, historical, historicalStatus, pending, runOptimize, simulateOutage, restored } = useWorkspace();
  const { openOutage, openHowWeKnow } = useUi();
  const reduced = useReducedMotion();
  const go = useSmoothNavigate();
  const stagger = !staggerPlayed && !reduced;
  staggerPlayed = true;
  const index = useMemo(() => Array.from({ length: 24 }, (_, h) => Number(workflow.historical_hourly_risk[h] ?? 0)), [workflow.historical_hourly_risk]);
  const placed = schedule?.placements.filter(p => p.status === 'scheduled' && p.reason !== 'Completed').length ?? 0;
  const confirmed = workflow.outages.filter(o => o.status === 'confirmed').length;
  const metrics = [
    { label: 'Tasks today', value: workflow.tasks.length, note: schedule ? `${placed} placed in the plan` : 'Not planned yet' },
    { label: 'Need power', value: workflow.tasks.filter(t => t.requires_electricity).length, note: 'Kept out of confirmed outages' },
    { label: 'Outage windows', value: workflow.outages.filter(o => o.status !== 'historical').length, note: confirmed ? `${confirmed} confirmed` : 'None confirmed' },
    { label: 'Past reports in context', value: historical?.rows ?? 0, note: 'Delhi, FY 2024–25', loading: historicalStatus === 'loading' },
  ];

  return <>
    <PageHeader title="Plan around the power you have." actions={<>
      <Button icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Add outage</Button>
      <Button variant="primary" icon={<Sparkles size={16} aria-hidden />} loading={pending === 'optimize'} disabled={!!pending} onClick={() => runOptimize()}>{schedule ? 'Re-optimize' : 'Optimize my day'}</Button>
    </>}>
      {dateLabel(workflow.horizon_start)}, {workflow.horizon_hours} hours from {timeLabel(workflow.horizon_start)}.
    </PageHeader>
    <p className={s.statusLine}>
      <StatusLabel kind={confirmed ? 'confirmed' : 'unknown'}>{confirmed ? 'Outage confirmed' : 'Supply unknown'}</StatusLabel>
      {confirmed ? 'Power tasks are planned around it.' : 'No live outage feed. Add a window when you hear of a cut.'}
      <button type="button" className={s.linkButton} onClick={openHowWeKnow}>How we know</button>
    </p>

    <div className={s.archBand}>{restored ? <DayArches workflow={workflow} schedule={schedule} /> : <Skeleton height={56} />}</div>

    <dl className={s.metrics}>{metrics.map((m, i) => <motion.div key={m.label} className={s.metric}
      initial={stagger ? { opacity: 0, y: 6 } : false} animate={{ opacity: 1, y: 0 }} transition={{ duration: .24, delay: stagger ? i * .05 : 0, ease: [.2, .8, .2, 1] }}>
      <dt>{m.label}</dt><dd>{m.loading || !restored ? <Skeleton height={36} width={72} /> : <CountUp id={m.label} value={m.value} />}</dd><dd className={s.metricNote}>{m.note}</dd>
    </motion.div>)}</dl>

    <div className={s.stack}>
      <Section title={schedule ? 'The plan' : 'Your day, before planning'} id="plan-heading"
        aside={<a href="/app/schedule" onClick={go('/app/schedule')} className={s.muted}>Open schedule</a>}>
        {pending && <div className={s.loadingBar} role="progressbar" aria-label={pending === 'reschedule' ? 'Replanning' : 'Planning'} />}
        {restored ? <Timeline workflow={workflow} schedule={schedule} /> : <div className={s.stack}>{[0, 1, 2, 3].map(i => <Skeleton key={i} height={40} />)}</div>}
        {!schedule && <p className={s.muted}>Dashed bars show each task’s length. Optimize to place them around dependencies, people, equipment and outages.</p>}
      </Section>

      <div className={s.split}>
        <Section title="When past outages started" id="hours-heading" aside={<StatusLabel kind="historical" hint="Delhi DISCOM reports from FY 2024–25. Context for planning, not a forecast of your supply." />}>
          {historicalStatus === 'loading' ? <Skeleton height={120} /> : historicalStatus === 'missing'
            ? <p className={s.muted}>The historical summary isn’t available offline yet. Connect once to cache it.</p>
            : <HourChart index={index} />}
          <a href="/app/data" onClick={go('/app/data')} className={s.muted}>See the data and its limits</a>
        </Section>
        <Section title="Try a power cut" id="sim-heading">
          <p className={s.muted}>Drop a confirmed two-hour outage 75 minutes into the day. GridShift keeps checkpointed work, moves power tasks after the cut and fills the gap with work that doesn’t need power.</p>
          <div><Button icon={<Activity size={16} aria-hidden />} loading={pending === 'reschedule'} disabled={!!pending} onClick={simulateOutage}>Simulate an outage</Button></div>
        </Section>
      </div>
    </div>
  </>;
}
