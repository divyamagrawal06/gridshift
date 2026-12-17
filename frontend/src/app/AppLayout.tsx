import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router';
import { motion } from 'motion/react';
import { SmoothNavLink } from '../lib/viewTransition';
import { CalendarClock, ChartColumn, ChevronsUpDown, CircleHelp, Database, Download, House, LayoutDashboard, LogIn, LogOut, PanelLeftClose, PanelLeftOpen, PhoneCall, Plus, Workflow } from 'lucide-react';
import { useWorkspace } from './workspace';
import { setAccount, useAccount } from './account';
import { HowWeKnow } from './HowWeKnow';
import { DayForm, OutageForm, TaskForm } from './Forms';
import { Toasts } from '../components/Feedback';
import { Logo } from '../components/Logo';
import styles from './AppLayout.module.css';

const NAV = [
  { to: '/app', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/app/workflow', label: 'Workflow', icon: Workflow },
  { to: '/app/schedule', label: 'Schedule', icon: CalendarClock },
  { to: '/app/live', label: 'Live call', icon: PhoneCall, phoneAgent: true },
  { to: '/app/evaluation', label: 'Evaluation', icon: ChartColumn },
  { to: '/app/data', label: 'Data', icon: Database },
];

type Ui = { openTask: () => void; openOutage: () => void; openHowWeKnow: () => void; openDay: () => void };
const UiContext = createContext<Ui>({ openTask: () => {}, openOutage: () => {}, openHowWeKnow: () => {}, openDay: () => {} });
export const useUi = () => useContext(UiContext);

/** Pages already opened this session: their sections rise in only on the first visit. */
const visited = new Set<string>();

/** The account corner: who this workspace belongs to, with the less-used actions in a small menu. */
function Account({ collapsed, onHelp }: { collapsed: boolean; onHelp: () => void }) {
  const { exportWorkspace } = useWorkspace();
  const { id, name, initials, note } = useAccount();
  const navigate = useNavigate();
  const signOut = () => { navigate('/'); setAccount('guest'); };
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => { if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close); document.addEventListener('keydown', close);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', close); };
  }, [open]);
  const pick = (fn: () => void) => () => { setOpen(false); fn(); };
  return <div className={styles.account} ref={ref}>
    {open && <motion.div className={styles.menu} role="menu" initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .15 }}>
      <button type="button" role="menuitem" onClick={pick(onHelp)}><CircleHelp size={17} aria-hidden />How GridShift works</button>
      <button type="button" role="menuitem" onClick={pick(exportWorkspace)}><Download size={17} aria-hidden />Download my data</button>
      <Link role="menuitem" to="/" onClick={() => setOpen(false)}><House size={17} aria-hidden />Home page</Link>
      {id === 'guest' ? <Link role="menuitem" to="/login" onClick={() => setOpen(false)}><LogIn size={17} aria-hidden />Sign in</Link>
        : <button type="button" role="menuitem" onClick={pick(signOut)}><LogOut size={17} aria-hidden />Sign out</button>}
    </motion.div>}
    <button type="button" className={styles.accountButton} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(o => !o)} title={collapsed ? name : undefined}>
      <span className={styles.avatar} aria-hidden>{initials}</span>
      {!collapsed && <><span className={styles.accountText}><b>{name}</b><small>{note}</small></span><ChevronsUpDown size={16} aria-hidden className={styles.accountChevron} /></>}
      {collapsed && <span className="visually-hidden">{name}, account menu</span>}
    </button>
  </div>;
}

const COLLAPSE_KEY = 'gridshift-sidebar-collapsed';

export function AppLayout() {
  const workspace = useWorkspace();
  const account = useAccount();
  const nav = NAV.filter(item => !item.phoneAgent || account.phoneAgent);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === '1');
  useEffect(() => { localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0'); }, [collapsed]);
  const { pathname } = useLocation();
  const isActive = (item: typeof NAV[number]) => item.end ? pathname === item.to || pathname === `${item.to}/` : pathname.startsWith(item.to);
  // Decided once per page, so a re-render (a toast, a saved change) never cuts the entrance short.
  const firstVisit = useMemo(() => !visited.has(pathname), [pathname]);
  useEffect(() => { visited.add(pathname); }, [pathname]);
  const pill = (id: string) => <motion.span layoutId={id} className={styles.navPill} transition={{ type: 'spring', stiffness: 520, damping: 42, mass: .8 }} aria-hidden />;
  const [modal, setModal] = useState<'task' | 'outage' | 'how' | 'day' | null>(null);
  const close = () => setModal(null);
  const scheduled = workspace.schedule?.placements.filter(p => p.status === 'scheduled' && p.reason !== 'Completed').length;
  const ui: Ui = { openTask: () => setModal('task'), openOutage: () => setModal('outage'), openHowWeKnow: () => setModal('how'), openDay: () => setModal('day') };

  return <UiContext.Provider value={ui}>
    <a className="skip-link" href="#main">Skip to content</a>
    <div className={styles.shell} data-collapsed={collapsed}>
      <aside className={styles.sidebar} data-collapsed={collapsed}>
        <div className={styles.top}>
          <Link to="/" className={styles.brand} aria-label="GridShift, go to the home page" title="Home page"><Logo size={32} showName={!collapsed} /></Link>
          <button type="button" className={styles.collapse} onClick={() => setCollapsed(c => !c)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
            {collapsed ? <PanelLeftOpen size={18} aria-hidden /> : <PanelLeftClose size={18} aria-hidden />}
          </button>
        </div>
        <button type="button" className={styles.newTask} onClick={ui.openTask} title={collapsed ? 'New task' : undefined}><Plus size={18} aria-hidden /><span>New task</span></button>
        <nav aria-label="App">
          <ul className={styles.nav}>{nav.map(item => <li key={item.to}><SmoothNavLink to={item.to} end={item.end} className={styles.navLink} title={collapsed ? item.label : undefined}>
            {isActive(item) && pill('nav-pill')}<item.icon size={19} aria-hidden className={styles.navIcon} /><span className={styles.navLabel}>{item.label}</span>
            {item.label === 'Schedule' && scheduled ? <span className={styles.badge}>{scheduled}<span className="visually-hidden"> tasks placed</span></span> : null}
          </SmoothNavLink></li>)}</ul>
        </nav>
        <Account collapsed={collapsed} onHelp={ui.openHowWeKnow} />
      </aside>

      <header className={styles.phoneBar}>
        <Link to="/" className={styles.brand} aria-label="GridShift, go to the home page"><Logo size={30} /></Link>
        <Account collapsed onHelp={ui.openHowWeKnow} />
      </header>

      <main id="main" className={styles.main} tabIndex={-1}>
        {/* Page changes crossfade through the View Transitions API (lib/viewTransition.tsx). The old
            AnimatePresence wrapper faded the new page out and back in, which read as a reload. */}
        <div className={styles.page} data-first={firstVisit}><Outlet /></div>
      </main>

      <nav className={styles.tabbar} aria-label="App">
        {nav.map(item => <SmoothNavLink key={item.to} to={item.to} end={item.end} className={styles.tab}>{isActive(item) && pill('tab-pill')}<item.icon size={20} aria-hidden /><span>{item.label}</span></SmoothNavLink>)}
      </nav>
    </div>
    <Toasts toasts={workspace.toasts} onDismiss={workspace.dismissToast} />
    <TaskForm open={modal === 'task'} tasks={workspace.workflow.tasks} horizonStart={workspace.workflow.horizon_start} onClose={close} onSave={task => { workspace.addTask(task); close(); }} />
    <OutageForm open={modal === 'outage'} horizonStart={workspace.workflow.horizon_start} onClose={close} onSave={outage => { close(); workspace.addOutage(outage); }} />
    <HowWeKnow open={modal === 'how'} onClose={close} />
    {modal === 'day' && <DayForm open horizonStart={workspace.workflow.horizon_start} hours={workspace.workflow.horizon_hours} onClose={close} onSave={(start, hours) => { close(); workspace.setWorkingDay(start, hours); }} />}
  </UiContext.Provider>;
}
