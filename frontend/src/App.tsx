import { useEffect, useMemo, useState } from 'react';
import Papa from 'papaparse';
import Home, { HomeLink, useHome } from './Home';
import { Activity, ArrowDownRight, ArrowRight, Bell, Bolt, Check, ChevronDown, CircleHelp, Clock3, CloudOff, CloudUpload, FileClock, FilePlus2, GitBranch, Grid2X2, Info, Layers3, ListChecks, Menu, MoreHorizontal, Plus, RefreshCw, Search, Settings2, ShieldAlert, Sparkles, Upload, Wifi, X } from 'lucide-react';
import { dataSummary, evaluate, health, optimize, reschedule } from './api';
import UpcomingCuts from './UpcomingCuts';
import { loadWorkspace, saveWorkspace } from './storage';
import { reportRowsToOutages } from './imports';
import BackupCard from './BackupCard';
import EsmiReportPanel from './EsmiReportPanel';
import LivePage, { LiveIcon, opensLive } from './LivePage';
import type { BackupPlan, EsmiHistoricalSummary, Evaluation, Outage, Schedule, Task, Workflow } from './types';

type View = 'live' | 'overview' | 'workflow' | 'schedule' | 'evaluation' | 'data';
type Historical = { dataset: string; rows: number; discoms: Record<string, { rows: number; valid_rows: number; malformed_rows: number; zero_length_rows: number; reports_by_start_hour: Record<string, number> }>; esmi_sample?: EsmiHistoricalSummary };

const start = '2026-11-30T08:00:00+05:30';
const plus = (minutes: number) => new Date(new Date(start).getTime() + minutes * 60_000).toISOString();
const demoWorkflow: Workflow = {
  horizon_start: start, horizon_hours: 10, historical_hourly_risk: {}, outages: [], tasks: [
    { id: 'prep', title: 'Prep dough & ingredients', duration_minutes: 45, dependencies: [], deadline: plus(180), priority: 4, resources: ['Asha'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
    { id: 'charge', title: 'Charge POS & phone', duration_minutes: 30, dependencies: [], deadline: plus(240), priority: 3, resources: ['Charger'], requires_electricity: true, checkpoint_minutes: 15, completed_minutes: 0 },
    { id: 'bake', title: 'Bake morning batch', duration_minutes: 90, dependencies: ['prep'], deadline: plus(300), priority: 5, resources: ['Asha', 'Oven'], requires_electricity: true, checkpoint_minutes: 30, completed_minutes: 0 },
    { id: 'pack', title: 'Pack online orders', duration_minutes: 60, dependencies: ['bake'], deadline: plus(420), priority: 5, resources: ['Asha'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
    { id: 'invoice', title: 'Update supplier ledger', duration_minutes: 45, dependencies: [], deadline: plus(480), priority: 2, resources: ['Asha'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
    { id: 'deliver', title: 'Hand off delivery orders', duration_minutes: 60, dependencies: ['pack'], deadline: plus(540), priority: 4, resources: ['Delivery'], requires_electricity: false, checkpoint_minutes: 30, completed_minutes: 0 },
    { id: 'messages', title: 'Reply to customer messages', duration_minutes: 30, dependencies: [], deadline: plus(240), priority: 3, resources: ['Asha'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
  ],
};

const nav: { id: View; label: string; icon: typeof Grid2X2; section?: string }[] = [
  { id: 'overview', label: 'Overview', icon: Grid2X2, section: 'WORKSPACE' },
  { id: 'workflow', label: 'Workflow', icon: GitBranch },
  { id: 'schedule', label: 'Schedule', icon: Clock3 },
  { id: 'live', label: 'Live call', icon: LiveIcon },
  { id: 'evaluation', label: 'Evaluation', icon: Activity, section: 'INSIGHTS' },
  { id: 'data', label: 'Data & reliability', icon: Layers3 },
];

const timeLabel = (value: string) => new Intl.DateTimeFormat('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true }).format(new Date(value));
const dateLabel = (value: string) => new Intl.DateTimeFormat('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }).format(new Date(value));
const durationLabel = (minutes: number) => minutes >= 60 ? `${Math.floor(minutes / 60)}h${minutes % 60 ? ` ${minutes % 60}m` : ''}` : `${minutes}m`;

export default function App() {
  const [view, setView] = useState<View>(() => opensLive() ? 'live' : 'overview');
  const [workflow, setWorkflow] = useState<Workflow>(demoWorkflow);
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [backupPlan, setBackupPlan] = useState<BackupPlan | null>(null);
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [historical, setHistorical] = useState<Historical | null>(null);
  const [importedCount, setImportedCount] = useState(() => Number(localStorage.getItem('gridshift-imported-count') ?? 0));
  const [apiStatus, setApiStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [showAddTask, setShowAddTask] = useState(false);
  const [showOutage, setShowOutage] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [query, setQuery] = useState('');
  const onHome = useHome();

  useEffect(() => {
    loadWorkspace().then(saved => {
      if (saved) { setWorkflow(saved.workflow); setSchedule(saved.schedule); }
    });
    health().then(() => setApiStatus('online')).catch(() => setApiStatus('offline'));
    dataSummary().then(data => applyHistorical(data as Historical)).catch(() => Promise.all([
      fetch('/data/trustbridge-summary.json').then(r => r.ok ? r.json() : null).catch(() => null),
      fetch('/data/esmi-summary.json').then(r => r.ok ? r.json() : null).catch(() => null),
    ]).then(([trustbridge, esmi]) => {
      if (trustbridge) applyHistorical({ ...trustbridge, ...(esmi ? { esmi_sample: esmi } : {}) } as Historical);
      else setHistorical(null);
    }));
    if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => undefined);
  }, []);

  const applyHistorical = (summary: Historical) => {
    setHistorical(summary);
    const counts = Array.from({ length: 24 }, (_, hour) => Object.values(summary.discoms).reduce((sum, discom) => sum + Number(discom.reports_by_start_hour[String(hour)] ?? 0), 0));
    const max = Math.max(...counts, 1);
    const historical_hourly_risk = Object.fromEntries(counts.map((count, hour) => [hour, Math.round(count * 100 / max)]));
    setWorkflow(current => ({ ...current, historical_hourly_risk }));
  };

  useEffect(() => { saveWorkspace(workflow, schedule); }, [workflow, schedule]);
  useEffect(() => { setBackupPlan(null); }, [workflow]);
  useEffect(() => { localStorage.setItem('gridshift-imported-count', String(importedCount)); }, [importedCount]);
  // With a recommended backup run, the Schedule page previews that plan; the saved schedule is unchanged.
  const backupRun = backupPlan?.window ? backupPlan : null;
  const shownSchedule = backupRun ? backupRun.schedule_with_backup : schedule;
  const plannedCount = workflow.tasks.length;
  const scheduledCount = schedule?.placements.filter(p => p.status === 'scheduled').length ?? 0;

  const runOptimize = async (next = workflow): Promise<Schedule | null> => {
    setBusy(true); setMessage('');
    try { const result = await optimize(next); setSchedule(result); setApiStatus('online'); setMessage('Schedule updated with CP-SAT.'); return result; }
    catch (error) { setApiStatus('offline'); setMessage(`Could not reach the scheduler: ${error instanceof Error ? error.message : 'offline'}. Your local workflow is still saved.`); return null; }
    finally { setBusy(false); }
  };
  const runReschedule = async (next: Workflow, current: Schedule | null, outage: Outage) => {
    if (!current) { await runOptimize(next); return; }
    setBusy(true); setMessage('');
    try { const result = await reschedule(next, current, outage); setWorkflow(result.workflow); setSchedule(result.schedule); setApiStatus('online'); setMessage('Work replanned. Completed checkpoint units were kept; power-dependent work was moved around the interruption.'); }
    catch (error) { setApiStatus('offline'); setMessage(`Could not reschedule: ${error instanceof Error ? error.message : 'offline'}. Your saved plan is still available.`); }
    finally { setBusy(false); }
  };
  const runEvaluation = async () => {
    setBusy(true); setMessage('');
    try { setEvaluation(await evaluate(workflow)); setApiStatus('online'); }
    catch { setApiStatus('offline'); setMessage('Evaluation needs the GridShift API. Your workflow remains available offline.'); }
    finally { setBusy(false); }
  };
  const addOutage = async (outage: Outage) => {
    const next = { ...workflow, outages: [...workflow.outages.filter(item => item.id !== outage.id), outage] };
    setWorkflow(next); setShowOutage(false);
    if (outage.status === 'confirmed') await runReschedule(next, schedule, outage);
    else setMessage('Planned outage saved. It is shown as advisory schedule context.');
  };
  const simulateOutage = async () => {
    const event: Outage = { id: `sim-${Date.now()}`, start: new Date(new Date(workflow.horizon_start).getTime() + 75 * 60_000).toISOString(), end: new Date(new Date(workflow.horizon_start).getTime() + 195 * 60_000).toISOString(), status: 'confirmed', scope: 'Demo workspace', source: 'Your outage simulation', reason: 'Unexpected supply interruption' };
    const next = { ...workflow, outages: [...workflow.outages, event] };
    setWorkflow(next); await runReschedule(next, schedule, event);
  };
  const importCsv = (file: File) => {
    Papa.parse<Record<string, string>>(file, { header: true, skipEmptyLines: true, complete: ({ data }) => {
      const records: Outage[] = reportRowsToOutages(data, file.name);
      if (!records.length) { setMessage('No valid report rows found. Check the source format and required date/start/end columns.'); return; }
      const hourlyCounts = Array.from({ length: 24 }, () => 0);
      for (const record of records) {
        const hour = Number(new Intl.DateTimeFormat('en-IN', { hour: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Kolkata' }).format(new Date(record.start)));
        if (Number.isInteger(hour) && hour >= 0 && hour < 24) hourlyCounts[hour] += 1;
      }
      const importedMax = Math.max(...hourlyCounts, 1);
      const importedRisk = hourlyCounts.map(count => Math.round(count * 100 / importedMax));
      setWorkflow(current => ({ ...current, historical_hourly_risk: Object.fromEntries(importedRisk.map((value, hour) => [hour, current.historical_hourly_risk[hour] === undefined ? value : Math.round((Number(current.historical_hourly_risk[hour]) + value) / 2)])) }));
      setImportedCount(count => count + records.length);
      setMessage(`${records.length.toLocaleString('en-IN')} historical reports imported into hour-of-day context. No rows were treated as future or confirmed outages.`);
    }, error: err => setMessage(`Could not read CSV: ${err.message}`) });
  };
  const exportWorkspace = () => {
    const payload = { schema_version: 1, workflow, schedule, imported_report_count: importedCount };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'gridshift-workspace.json';
    link.click();
    URL.revokeObjectURL(url);
    setMessage('Workspace export downloaded. Keep it private because it includes task details.');
  };
  const filteredTasks = workflow.tasks.filter(task => task.title.toLowerCase().includes(query.toLowerCase()));
  const riskByHour = useMemo(() => Array.from({ length: 24 }, (_, hour) => Number(workflow.historical_hourly_risk[hour] ?? 0)), [workflow.historical_hourly_risk]);
  const displayedTitle = nav.find(item => item.id === view)?.label ?? 'Overview';

  if (onHome) return <Home />;

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
      <div className="brand"><div className="brand-mark"><Bolt size={20} fill="currentColor" /></div><div><b>gridshift</b><span>POWER-AWARE WORK</span></div><button className="mobile-close" onClick={() => setMobileNav(false)} aria-label="Close navigation"><X size={18} /></button></div>
      <div className="workspace-switch"><div className="workspace-avatar">AS</div><div className="workspace-copy"><b>Asha's Bakehouse</b><span>Microbusiness · Delhi</span></div><ChevronDown size={16} /></div>
      <nav aria-label="Main navigation">{nav.map(item => <div key={item.id}>{item.section && <div className="nav-section">{item.section}</div>}<button className={`nav-item ${view === item.id ? 'active' : ''}`} onClick={() => { setView(item.id); setMobileNav(false); }}><item.icon size={18} strokeWidth={1.8} />{item.label}{item.id === 'schedule' && schedule && <i>{scheduledCount}</i>}</button></div>)}</nav>
      <div className="sidebar-bottom"><div className="sync-card"><div className="sync-icon"><Wifi size={16} /></div><div><b>{apiStatus === 'online' ? 'Scheduler connected' : 'Working offline'}</b><span>{apiStatus === 'online' ? 'Local copy is up to date' : 'Changes saved on this device'}</span></div><span className={`sync-dot ${apiStatus}`} /></div><button className="nav-item"><Settings2 size={18} />Settings</button><div className="profile-row"><div className="profile-avatar">AS</div><div><b>Asha Sharma</b><span>Owner</span></div><MoreHorizontal size={18} /></div></div>
    </aside>

    <main className="main-area">
      <header className="topbar"><button className="mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open navigation"><Menu size={21} /></button><HomeLink /><div className="breadcrumbs"><span>Workspace</span><ArrowRight size={14} /><b>{displayedTitle}</b></div><div className="topbar-actions"><div className={`connection-pill ${apiStatus}`}><span />{apiStatus === 'online' ? 'Live scheduler' : apiStatus === 'checking' ? 'Checking connection' : 'Offline mode'}</div><button className="icon-button" aria-label="Help"><CircleHelp size={19} /></button><button className="icon-button notification" aria-label="Notifications"><Bell size={19} /><i /></button><div className="top-avatar">AS</div></div></header>

      <div className="content-wrap">
        {message && <div className="toast" role="status"><Info size={16} />{message}<button onClick={() => setMessage('')} aria-label="Dismiss"><X size={15} /></button></div>}
        {view === 'live' && <LivePage />}
        {view === 'overview' && <>
          <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-dot" />MONDAY, 30 NOVEMBER 2026</div><h1>Plan around the power you have.</h1><p>Keep the day moving, even when the electricity doesn’t.</p></div><div className="heading-actions"><button className="button secondary" onClick={() => setShowOutage(true)}><FilePlus2 size={16} />Add outage</button><button className="button primary" onClick={() => runOptimize()} disabled={busy}><Sparkles size={16} />{busy ? 'Planning…' : 'Optimize my day'}</button></div></div>
          <div className="notice-line"><span className="status-chip unknown"><span />Current supply unknown</span><span className="notice-copy">No live outage feed is connected. Historical reports below are context only.</span><button className="text-button" onClick={() => setView('data')}>See data sources <ArrowRight size={14} /></button></div>
          <div className="metrics-grid"><Metric icon={<ListChecks />} label="Tasks in your day" value={`${plannedCount}`} note={`${scheduledCount || 0} placed in the latest schedule`} tint="green" /><Metric icon={<Bolt />} label="Need electricity" value={`${workflow.tasks.filter(t => t.requires_electricity).length}`} note="Power-dependent tasks" tint="yellow" /><Metric icon={<Clock3 />} label="Work with checkpoints" value={`${workflow.tasks.filter(t => t.checkpoint_minutes < t.duration_minutes).length}`} note="Progress can be recovered" tint="blue" /><Metric icon={<Activity />} label="Historic reports" value={historical ? historical.rows.toLocaleString('en-IN') : '—'} note="Delhi DISCOM reports · FY 2024–25" tint="purple" /></div>
          <div className="overview-grid"><section className="panel day-panel"><div className="panel-header"><div><span className="section-kicker">TODAY’S PLAN</span><h2>Your work, in a better order</h2></div><button className="icon-button soft" onClick={() => runOptimize()} aria-label="Refresh schedule"><RefreshCw size={17} /></button></div><div className="task-list">{(schedule?.placements.length ? [...schedule.placements].sort((a,b) => (a.status === 'scheduled' ? new Date(a.start).getTime() : Infinity) - (b.status === 'scheduled' ? new Date(b.start).getTime() : Infinity)).slice(0, 5).map(p => ({ placement: p, task: workflow.tasks.find(t => t.id === p.task_id)! })) : workflow.tasks.slice(0, 5).map(task => ({ task, placement: undefined }))).map(({ task, placement }) => task && <TaskRow key={task.id} task={task} placement={placement} />)}</div><button className="panel-link" onClick={() => setView('schedule')}>View full schedule <ArrowRight size={15} /></button></section>
            <section className="panel reliability-panel"><div className="panel-header"><div><span className="section-kicker">HISTORICAL CONTEXT</span><h2>When reports tend to begin</h2></div><button className="icon-button soft" aria-label="About historical reports" onClick={() => setView('data')}><Info size={17} /></button></div><p className="panel-subtitle">Delhi reports by start hour · 2024–25. Not a forecast.</p><div className="hour-chart"><div className="chart-y-axis"><span>More</span><span>Fewer</span></div><div className="hour-bars">{riskByHour.map((value, hour) => <div className="hour-column" key={hour}><div className="hour-bar-track"><div className="hour-bar" style={{ height: `${Math.max(3, value)}%`, opacity: .35 + value / 150 }} title={`${value} relative report index`} /></div>{hour % 3 === 0 && <span>{String(hour).padStart(2,'0')}</span>}</div>)}</div></div><div className="chart-legend"><span className="legend-dot historic" />Relative report count by reported start hour <span className="chart-period">24h</span></div><button className="panel-link" onClick={() => setView('data')}>Explore reliability data <ArrowRight size={15} /></button></section></div>
          <div className="bottom-grid"><section className="panel graph-panel"><div className="panel-header"><div><span className="section-kicker">WORKFLOW MAP</span><h2>Everything connected</h2></div><button className="panel-link inline" onClick={() => setView('workflow')}>Edit workflow <ArrowRight size={14} /></button></div><DependencyGraph tasks={filteredTasks.slice(0, 6)} /></section><section className="outage-card"><div className="outage-head"><div className="outage-icon"><ShieldAlert size={19} /></div><span className="status-chip clear"><span />No confirmed outage</span><MoreHorizontal size={19} /></div><h2>Be ready when the lights go out.</h2><p>Run a disruption simulation to see how GridShift protects progress and keeps non-electric work moving.</p><button className="button dark" onClick={simulateOutage} disabled={busy}><Activity size={16} />Simulate an outage</button><div className="checkpoint-note"><span><Check size={13} /></span>Checkpoint-aware recovery enabled</div></section></div>
        </>}

        {view === 'workflow' && <><div className="page-heading compact"><div><div className="eyebrow">YOUR WORKFLOW</div><h1>Work that fits together.</h1><p>Add dependencies, resources, deadlines and power needs.</p></div><div className="heading-actions"><button className="button secondary" onClick={() => setShowOutage(true)}><FilePlus2 size={16} />Add outage</button><button className="button primary" onClick={() => setShowAddTask(true)}><Plus size={17} />Add a task</button></div></div><section className="panel workflow-panel"><div className="workflow-toolbar"><div className="searchbox"><Search size={16} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Find a task" /></div><span className="muted">{filteredTasks.length} tasks · {workflow.tasks.length} total</span></div><div className="workflow-table"><div className="workflow-table-head"><span>TASK</span><span>DEPENDS ON</span><span>TIME</span><span>POWER</span><span>PRIORITY</span><span /></div>{filteredTasks.map(task => <div className="workflow-table-row" key={task.id}><div className="task-name-cell"><div className={`task-mini-icon ${task.requires_electricity ? 'needs-power' : ''}`}>{task.requires_electricity ? <Bolt size={15} /> : <Check size={15} />}</div><div><b>{task.title}</b><span>{task.resources.join(' · ') || 'No shared resource'}</span></div></div><div className="dependency-tags">{task.dependencies.length ? task.dependencies.map(dep => <span key={dep}>{workflow.tasks.find(t=>t.id===dep)?.title ?? dep}</span>) : <span className="muted">Starts independently</span>}</div><div className="duration-cell">{durationLabel(task.duration_minutes)}<small>by {timeLabel(task.deadline)}</small></div><div>{task.requires_electricity ? <span className="power-tag"><Bolt size={13} />Required</span> : <span className="neutral-tag">Not needed</span>}</div><Priority value={task.priority} /><div><button className="icon-button soft" onClick={() => setWorkflow(current => ({ ...current, tasks: current.tasks.filter(item => item.id !== task.id && !item.dependencies.includes(task.id)) }))} aria-label={`Remove ${task.title}`}><X size={15} /></button></div></div>)}</div><div className="workflow-footer"><div><Info size={15} />Dependencies must be acyclic. Deleting a task also removes its dependent links.</div><button className="button primary" onClick={() => runOptimize()} disabled={busy}><Sparkles size={15} />Optimize workflow</button></div></section><section className="panel graph-large"><div className="panel-header"><div><span className="section-kicker">DEPENDENCY GRAPH</span><h2>What unlocks what</h2></div><span className="muted">Arrows show prerequisites</span></div><DependencyGraph tasks={workflow.tasks} large /></section></>}

        {view === 'schedule' && <><div className="page-heading compact"><div><div className="eyebrow">{dateLabel(workflow.horizon_start).toUpperCase()} · {workflow.horizon_hours}-HOUR WINDOW</div><h1>A day that can adapt.</h1><p>Checkpoints preserve recoverable work when a disruption happens.</p></div><div className="heading-actions"><button className="button secondary" onClick={simulateOutage} disabled={busy}><Activity size={16} />Simulate outage</button><button className="button primary" onClick={() => runOptimize()} disabled={busy}><Sparkles size={16} />{busy ? 'Planning…' : 'Re-optimize'}</button></div></div><div className="schedule-callout"><div className="callout-symbol"><CloudOff size={18} /></div><div><b>Current electricity conditions are unknown.</b><span>Historical context does not confirm a future outage. Add a planned window or simulate a confirmed interruption.</span></div><button className="text-button" onClick={() => setShowOutage(true)}>Add a window <ArrowRight size={14} /></button></div><BackupCard workflow={workflow} plan={backupPlan} onPlan={setBackupPlan} onAddOutage={() => setShowOutage(true)} /><section className="panel timeline-panel"><div className="panel-header"><div><span className="section-kicker">GANTT TIMELINE</span><h2>{backupRun ? `Plan with ${backupRun.backup.label}` : schedule ? 'CP-SAT optimized schedule' : 'Schedule preview'}</h2></div><div className="timeline-legend"><span><i className="electric" />Power required</span><span><i className="flex" />Flexible work</span><span><i className="outage" />Outage</span>{backupRun && <span><i className="backup" />Backup on</span>}</div></div><Gantt workflow={workflow} schedule={shownSchedule} backup={backupRun} /></section><div className="schedule-lower"><section className="panel schedule-detail"><div className="panel-header"><div><span className="section-kicker">TASK PLACEMENTS</span><h2>What happens next</h2></div><span className="muted">{shownSchedule ? shownSchedule.solver_status : 'No solver result yet'}</span></div>{shownSchedule?.placements.length ? shownSchedule.placements.map(p => { const task=workflow.tasks.find(t=>t.id===p.task_id); return task && <TaskRow key={p.task_id} task={task} placement={p} />; }) : <div className="empty-state"><Clock3 size={24} /><b>Build your first schedule</b><span>GridShift will place tasks around dependencies and resources.</span><button className="button primary" onClick={() => runOptimize()} disabled={busy}>Optimize now</button></div>}</section><section className="panel recovery-panel"><div className="recovery-icon"><RefreshCw size={17} /></div><span className="section-kicker">RECOVERABLE PROGRESS</span><h2>Work survives the interruption.</h2><p>Tasks with checkpoints keep completed work. Any uncheckpointed segment is replayed after power returns.</p><div className="checkpoint-list">{workflow.tasks.filter(t => t.requires_electricity).map(t => <div key={t.id}><span>{t.title}</span><b>Every {durationLabel(t.checkpoint_minutes)}</b></div>)}</div></section></div></>}

        {view === 'evaluation' && <><div className="page-heading compact"><div><div className="eyebrow">SCHEDULING POLICIES</div><h1>Compare the choices.</h1><p>One task set, one outage scenario. Simulated results, not measured impact.</p></div><button className="button primary" onClick={runEvaluation} disabled={busy}><Activity size={16} />{busy ? 'Running simulation…' : 'Run comparison'}</button></div><div className="evaluation-label"><Info size={16} /><div><b>Illustrative simulation only</b><span>GridShift compares four dispatch policies using this workspace’s task data. Scenario events are revealed to each policy only when they begin; no future-data leakage is used to make prior decisions.</span></div></div>{evaluation ? <><div className="evaluation-headline"><div><span className="section-kicker">SCENARIO {evaluation.scenario_id}</span><h2>Same tasks. Same outage events.</h2></div><span className="simulation-tag"><Activity size={13} />{evaluation.label}</span></div><div className="evaluation-table"><div className="evaluation-row evaluation-th"><span>POLICY</span><span>COMPLETED</span><span>LOST WORK</span><span>IDLE TIME</span><span>DEADLINE MISSES</span></div>{evaluation.policies.map((row, i) => <div className={`evaluation-row ${i === 0 ? 'winner-row' : ''}`} key={row.policy}><span className="policy-name">{i === 0 ? <Sparkles size={16} /> : <span className="policy-number">0{i}</span>}{row.policy}{i === 0 && <em>OPTIMIZED</em>}</span><span className="completion-cell"><b>{row.completed_rate_pct}%</b><span>{row.completed_tasks} / {workflow.tasks.length} tasks</span></span><span>{row.lost_work_minutes} <small>min</small></span><span>{row.idle_minutes} <small>min</small></span><span>{row.deadline_violations}</span></div>)}</div><p className="evaluation-footnote">{evaluation.scenario_description}</p><p className="evaluation-footnote">Metrics are computed from the deterministic scenario, not from household observations. Use real source outage history for replay only after validating temporal and geographic coverage.</p></> : <div className="evaluation-empty panel"><div className="eval-illustration"><div><Activity size={29} /></div><span className="eval-line one" /><span className="eval-line two" /><span className="eval-line three" /></div><h2>See how the schedule holds up.</h2><p>Run GridShift, FIFO, earliest-deadline-first, and an electricity-aware greedy policy against the same scenario.</p><button className="button primary" onClick={runEvaluation} disabled={busy}><Activity size={16} />Run scenario comparison</button></div>}</>}

        {view === 'data' && <><div className="page-heading compact"><div><div className="eyebrow">EVIDENCE & PROVENANCE</div><h1>Know what the data can say.</h1><p>Separate historical reports, confirmed interruptions and unknown conditions.</p></div><div className="heading-actions"><button className="button secondary" onClick={exportWorkspace}><CloudUpload size={16} />Export workspace</button><label className="button secondary upload-button"><Upload size={16} />Import DISCOM CSV<input type="file" accept=".csv,text/csv" onChange={e => e.target.files?.[0] && importCsv(e.target.files[0])} /></label></div></div><div className="evidence-cards"><EvidenceCard type="historic" title="Historical reports" text="Past utility records give context. They do not describe current supply or forecast the next outage." /><EvidenceCard type="confirmed" title="Confirmed outage" text="A time window you imported or confirmed. Electric tasks avoid it when the schedule is optimized." /><EvidenceCard type="unknown" title="Unknown conditions" text="No verified current signal is available. Unknown never means reliable power." /></div><UpcomingCuts /><section className="panel source-panel"><div className="panel-header"><div><span className="section-kicker">INCLUDED HISTORICAL SUMMARY</span><h2>TrustBridge Foundation · Delhi</h2></div><span className="source-date"><FileClock size={14} />FY 2024–25</span></div><p className="panel-subtitle">Processed actual CSV reports from BRPL, BYPL and TPDDL. Rows are displayed as historical reports because source formats and reporting coverage differ by DISCOM.</p><div className="source-stats">{Object.entries(historical?.discoms ?? {}).map(([name, info]) => <div key={name}><b>{info.rows.toLocaleString('en-IN')}</b><span>{name} rows</span><small>{info.malformed_rows ? `${info.malformed_rows} malformed` : info.zero_length_rows ? `${info.zero_length_rows} zero-length reports flagged` : 'All rows parsed'}</small></div>)}</div><div className="data-source-footer"><div><Check size={15} /><span>{historical?.rows.toLocaleString('en-IN') ?? '32,697'} rows validated · aggregates are bundled, raw reports are not.{importedCount ? ` ${importedCount.toLocaleString('en-IN')} local report rows imported.` : ''}</span></div><a href="https://github.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25" target="_blank" rel="noreferrer">View source repository <ArrowRight size={14} /></a></div></section><EsmiReportPanel report={historical?.esmi_sample} /><section className="panel source-panel import-panel"><div className="panel-header"><div><span className="section-kicker">BRING YOUR OWN DATA</span><h2>Import planned or historical outage rows</h2></div><CloudUpload size={19} /></div><p className="panel-subtitle">Use DISCOM CSV exports with Date, start time and end time columns. Imports are held locally in this browser until synced.</p><div className="import-actions"><label className="button secondary upload-button"><Upload size={15} />Choose CSV<input type="file" accept=".csv,text/csv" onChange={e => e.target.files?.[0] && importCsv(e.target.files[0])} /></label><button className="button secondary" onClick={() => setShowOutage(true)}><Plus size={15} />Add a manual window</button></div></section></>}
      </div>
      <footer className="app-footer"><span>GridShift <span>·</span> planning for the unpredictable</span><span><span className="footer-dot" />{apiStatus === 'online' ? 'API connected' : 'Offline-first workspace'} <span>·</span> Saved on this device</span></footer>
    </main>
    {showAddTask && <TaskModal tasks={workflow.tasks} onClose={() => setShowAddTask(false)} onSave={task => { setWorkflow(w => ({ ...w, tasks: [...w.tasks, task] })); setShowAddTask(false); setMessage('Task added to your workflow.'); }} />}
    {showOutage && <OutageModal onClose={() => setShowOutage(false)} onSave={addOutage} horizon={workflow.horizon_start} />}
  </div>;
}

function Metric({ icon, label, value, note, tint }: { icon: React.ReactNode; label: string; value: string; note: string; tint: string }) { return <div className="metric-card"><div className={`metric-icon ${tint}`}>{icon}</div><span>{label}</span><b>{value}</b><small>{note}</small></div>; }
function Priority({ value }: { value: number }) { return <div className="priority" aria-label={`Priority ${value}`}>{Array.from({ length: 5 }, (_, i) => <i key={i} className={i < value ? 'filled' : ''} />)}</div>; }

function TaskRow({ task, placement }: { task: Task; placement?: { start: string; end: string; status: string; reason?: string } }) {
  return <div className="task-row"><div className={`task-icon ${task.requires_electricity ? 'power' : 'flexible'}`}>{task.requires_electricity ? <Bolt size={15} /> : <Check size={15} />}</div><div className="task-row-copy"><b>{task.title}</b><span>{placement?.reason === 'Completed' ? 'Completed' : placement?.status === 'scheduled' ? `${timeLabel(placement.start)} – ${timeLabel(placement.end)}` : placement?.reason ?? `${durationLabel(task.duration_minutes)} · ${task.resources[0] ?? 'Flexible'}`}</span></div><div className="task-row-end"><Priority value={task.priority} />{placement?.status === 'scheduled' ? <span className="scheduled-check"><Check size={13} /></span> : <span className="task-row-duration">{durationLabel(task.duration_minutes)}</span>}</div></div>;
}

function DependencyGraph({ tasks, large = false }: { tasks: Task[]; large?: boolean }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const cols = large ? 3 : 2;
  return <div className={`dependency-graph ${large ? 'large-graph' : ''}`} style={{ '--cols': cols } as React.CSSProperties}>{tasks.map((task, i) => {
    const downstream = tasks.filter(candidate => candidate.dependencies.includes(task.id));
    const connected = selectedId === task.id || task.dependencies.includes(selectedId ?? '') || downstream.some(candidate => candidate.id === selectedId);
    return <div className="graph-node-wrap" key={task.id}><div role="button" tabIndex={0} aria-pressed={selectedId === task.id} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); setSelectedId(selectedId === task.id ? null : task.id); } }} onClick={() => setSelectedId(selectedId === task.id ? null : task.id)} className={`graph-node ${task.requires_electricity ? 'node-power' : ''} ${connected ? 'node-connected' : ''} ${selectedId === task.id ? 'node-selected' : ''}`}><div className="graph-node-top"><span>{String(i + 1).padStart(2, '0')}</span>{task.requires_electricity ? <Bolt size={13} /> : <Check size={13} />}</div><b>{task.title}</b><div className="graph-node-meta">{durationLabel(task.duration_minutes)} <span>·</span> P{task.priority}</div>{task.dependencies.length > 0 && <div className="graph-deps"><ArrowDownRight size={12} />after {task.dependencies.map(d => tasks.find(t => t.id === d)?.title ?? d).join(', ')}</div>}{selectedId === task.id && <div className="graph-selected-detail">{task.dependencies.length ? `After ${task.dependencies.map(d => tasks.find(t => t.id === d)?.title ?? d).join(', ')}` : 'Can start independently'}{downstream.length ? ` · Unlocks ${downstream.map(d => d.title).join(', ')}` : ''}</div>}</div>{i < tasks.length - 1 && i % cols !== cols - 1 && <span className="graph-connector" />}</div>;
  })}</div>;
}

function Gantt({ workflow, schedule, backup }: { workflow: Workflow; schedule: Schedule | null; backup: BackupPlan | null }) {
  const horizonStart = new Date(workflow.horizon_start).getTime();
  const horizon = workflow.horizon_hours * 60 * 60_000;
  const placements = new Map((schedule?.placements ?? []).map(p => [p.task_id, p]));
  const ticks = Array.from({ length: workflow.horizon_hours / 2 + 1 }, (_, i) => i * 2);
  return <div className="gantt-wrap"><div className="gantt-head"><div className="gantt-label-spacer">TASK</div><div className="gantt-scale">{ticks.map(hour => <span key={hour} style={{ left: `${hour / workflow.horizon_hours * 100}%` }}>{timeLabel(new Date(horizonStart + hour * 3600_000).toISOString())}</span>)}</div></div><div className="gantt-body">{workflow.tasks.map(task => { const placement = placements.get(task.id); const startMs = placement ? new Date(placement.start).getTime() : horizonStart; const endMs = placement ? new Date(placement.end).getTime() : startMs + task.duration_minutes * 60_000; const left = Math.max(0, (startMs - horizonStart) / horizon * 100); const width = Math.max(2, Math.min(100 - left, (endMs - startMs) / horizon * 100)); return <div className="gantt-row" key={task.id}><div className="gantt-task-label"><span className={task.requires_electricity ? 'label-power' : ''}>{task.requires_electricity ? <Bolt size={13} /> : <Check size={13} />}</span><b>{task.title}</b></div><div className="gantt-track">{ticks.slice(0, -1).map(tick => <i className="gantt-grid-line" key={tick} style={{ left: `${tick / workflow.horizon_hours * 100}%` }} />)}{workflow.outages.filter(o => o.status !== 'historical').map(o => { const outageLeft = Math.max(0, (new Date(o.start).getTime() - horizonStart) / horizon * 100); const outageWidth = Math.max(0, (new Date(o.end).getTime() - new Date(o.start).getTime()) / horizon * 100); return outageLeft < 100 && <span key={o.id} className={`gantt-outage ${o.status}`} style={{ left: `${outageLeft}%`, width: `${Math.min(outageWidth,100-outageLeft)}%` }} title={`${o.status} · ${timeLabel(o.start)}–${timeLabel(o.end)}`} />; })}{backup?.window && <span className="gantt-backup" style={{ left: `${(new Date(backup.window.start).getTime() - horizonStart) / horizon * 100}%`, width: `${backup.runtime_minutes * 60_000 / horizon * 100}%` }} title={`${backup.backup.label} · ${timeLabel(backup.window.start)}–${timeLabel(backup.window.end)}`} />}{placement?.reason === 'Completed' && <span className="gantt-done">Done</span>}{placement?.status === 'scheduled' && placement.reason !== 'Completed' && <div className={`gantt-bar ${task.requires_electricity ? 'bar-power' : 'bar-flex'}`} style={{ left: `${left}%`, width: `${width}%` }} title={`${task.title} · ${timeLabel(placement.start)}–${timeLabel(placement.end)}`}><span />{width > 10 && task.title}</div>}{placement?.status === 'unscheduled' && <span className="gantt-unscheduled" title={placement.reason}>No slot</span>}</div></div>; })}</div><div className="gantt-foot"><span><span className="mini-checkpoint" />Dashed marker indicates checkpoint interval during execution</span><span>{schedule ? `${scheduledCountLabel(schedule)} placed` : 'Preview · optimize for a solver schedule'}</span></div></div>;
}
function scheduledCountLabel(schedule: Schedule) { return `${schedule.placements.filter(p => p.status === 'scheduled').length} of ${schedule.placements.length} tasks`; }

function EvidenceCard({ type, title, text }: { type: 'historic' | 'confirmed' | 'unknown'; title: string; text: string }) { const icon = type === 'historic' ? <FileClock size={17} /> : type === 'confirmed' ? <Check size={17} /> : <CircleHelp size={17} />; return <div className={`evidence-card evidence-${type}`}><div>{icon}</div><section><b>{title}</b><span>{text}</span></section></div>; }

function TaskModal({ tasks, onClose, onSave }: { tasks: Task[]; onClose: () => void; onSave: (task: Task) => void }) {
  const [title, setTitle] = useState(''); const [duration, setDuration] = useState(60); const [priority, setPriority] = useState(3); const [electric, setElectric] = useState(false); const [dependency, setDependency] = useState(''); const [resource, setResource] = useState('Asha');
  return <Modal title="Add a task" subtitle="Add a piece of work to your day" onClose={onClose}><form onSubmit={e => { e.preventDefault(); if (!title.trim()) return; onSave({ id: `task-${Date.now()}`, title: title.trim(), duration_minutes: duration, dependencies: dependency ? [dependency] : [], deadline: new Date(new Date(start).getTime() + 8 * 3600_000).toISOString(), priority, resources: resource ? [resource] : [], requires_electricity: electric, checkpoint_minutes: Math.min(30, duration), completed_minutes: 0 }); }}><label className="form-field">Task name<input autoFocus value={title} onChange={e => setTitle(e.target.value)} placeholder="e.g. Prepare customer orders" required /></label><div className="form-row"><label className="form-field">Time needed (minutes)<input type="number" min="15" step="15" value={duration} onChange={e => setDuration(Number(e.target.value))} /></label><label className="form-field">Priority<select value={priority} onChange={e => setPriority(Number(e.target.value))}>{[1,2,3,4,5].map(v => <option key={v} value={v}>{v} · {v === 5 ? 'Urgent' : v === 1 ? 'Low' : 'Normal'}</option>)}</select></label></div><label className="form-field">Needs to happen after<select value={dependency} onChange={e => setDependency(e.target.value)}><option value="">No dependency</option>{tasks.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}</select></label><label className="form-field">Resource<input value={resource} onChange={e => setResource(e.target.value)} placeholder="Person or equipment" /></label><label className="check-field"><input type="checkbox" checked={electric} onChange={e => setElectric(e.target.checked)} /><span><Bolt size={15} /> Requires electricity during the task</span></label><div className="modal-actions"><button type="button" className="button secondary" onClick={onClose}>Cancel</button><button className="button primary" type="submit"><Plus size={15} />Add task</button></div></form></Modal>;
}

function OutageModal({ onClose, onSave, horizon }: { onClose: () => void; onSave: (outage: Outage) => void; horizon: string }) {
  const localDate = new Date(horizon).toISOString().slice(0, 10); const [date, setDate] = useState(localDate); const [from, setFrom] = useState('10:00'); const [to, setTo] = useState('11:00'); const [status, setStatus] = useState<'planned'|'confirmed'>('planned'); const [scope, setScope] = useState('Local supply');
  return <Modal title="Add an outage window" subtitle="Keep reports and confirmed supply changes distinct" onClose={onClose}><form onSubmit={e => { e.preventDefault(); const startDate = new Date(`${date}T${from}:00+05:30`); const endDate = new Date(`${date}T${to}:00+05:30`); if (endDate <= startDate) endDate.setDate(endDate.getDate() + 1); onSave({ id: `outage-${Date.now()}`, start: startDate.toISOString(), end: endDate.toISOString(), status, scope: scope || 'Local supply', source: 'Manual household entry', reason: status === 'confirmed' ? 'Confirmed interruption' : 'Planned maintenance' }); }}><label className="form-field">Date<input type="date" value={date} onChange={e => setDate(e.target.value)} required /></label><div className="form-row"><label className="form-field">Starts at<input type="time" value={from} onChange={e => setFrom(e.target.value)} required /></label><label className="form-field">Ends at<input type="time" value={to} onChange={e => setTo(e.target.value)} required /></label></div><label className="form-field">Area or connection<input value={scope} onChange={e => setScope(e.target.value)} placeholder="e.g. Ward 12 · home connection" /></label><label className="form-field">Evidence status<select value={status} onChange={e => setStatus(e.target.value as 'planned'|'confirmed')}><option value="planned">Planned · advisory</option><option value="confirmed">Confirmed · avoid power tasks</option></select></label><div className="modal-note"><Info size={15} />Confirmed windows are used as hard constraints. Historical reports are never marked confirmed automatically.</div><div className="modal-actions"><button type="button" className="button secondary" onClick={onClose}>Cancel</button><button className="button primary" type="submit"><Check size={15} />Save window</button></div></form></Modal>;
}

function Modal({ title, subtitle, onClose, children }: { title: string; subtitle: string; onClose: () => void; children: React.ReactNode }) { return <div className="modal-backdrop" role="presentation" onMouseDown={e => e.target === e.currentTarget && onClose()}><section className="modal" role="dialog" aria-modal="true" aria-label={title}><div className="modal-top"><div><h2>{title}</h2><span>{subtitle}</span></div><button onClick={onClose} className="icon-button soft" aria-label="Close dialog"><X size={18} /></button></div>{children}</section></div>; }
