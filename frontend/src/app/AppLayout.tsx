import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router';
import { motion } from 'motion/react';
import { SmoothNavLink } from '../lib/viewTransition';
import { Activity, CircleHelp, Clock3, GitBranch, LayoutGrid, Layers3, LogIn, LogOut, PhoneCall } from 'lucide-react';
import { useWorkspace } from './workspace';
import { setAccount, useAccount } from './account';
import { HowWeKnow } from './HowWeKnow';
import { OutageForm, TaskForm } from './Forms';
import { Toasts } from '../components/Feedback';
import { Logo } from '../components/Logo';
import { HomeLink } from '../Home';
import { PHONE, useMedia } from '../lib/useMedia';
import styles from './AppLayout.module.css';

const NAV = [
  { to: '/app', label: 'Overview', icon: LayoutGrid, end: true },
  { to: '/app/workflow', label: 'Workflow', icon: GitBranch },
  { to: '/app/schedule', label: 'Schedule', icon: Clock3 },
  { to: '/app/live', label: 'Live call', icon: PhoneCall, phoneAgent: true },
  { to: '/app/evaluation', label: 'Evaluation', icon: Activity },
  { to: '/app/data', label: 'Data', icon: Layers3 },
];

type Ui = { openTask: () => void; openOutage: () => void; openHowWeKnow: () => void };
const UiContext = createContext<Ui>({ openTask: () => {}, openOutage: () => {}, openHowWeKnow: () => {} });
export const useUi = () => useContext(UiContext);

/** Pages already opened this session: their sections rise in only on the first visit. */
const visited = new Set<string>();

export function AppLayout() {
  const workspace = useWorkspace();
  // Exactly one Home link at a time: the sidebar on larger screens, the top bar on phones.
  const phone = useMedia(PHONE);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const account = useAccount();
  const signedIn = account.id !== 'guest';
  const nav = NAV.filter(item => !item.phoneAgent || account.phoneAgent);
  const signOut = () => { navigate('/'); setAccount('guest'); };
  const isActive = (item: typeof NAV[number]) => item.end ? pathname === item.to || pathname === `${item.to}/` : pathname.startsWith(item.to);
  // Decided once per page, so a re-render (a toast, a saved change) never cuts the entrance short.
  const firstVisit = useMemo(() => !visited.has(pathname), [pathname]);
  useEffect(() => { visited.add(pathname); }, [pathname]);
  const pill = (id: string) => <motion.span layoutId={id} className={styles.navPill} transition={{ type: 'spring', stiffness: 520, damping: 42, mass: .8 }} aria-hidden />;
  const [modal, setModal] = useState<'task' | 'outage' | 'how' | null>(null);
  const close = () => setModal(null);
  const scheduled = workspace.schedule?.placements.filter(p => p.status === 'scheduled' && p.reason !== 'Completed').length;
  const ui: Ui = { openTask: () => setModal('task'), openOutage: () => setModal('outage'), openHowWeKnow: () => setModal('how') };

  return <UiContext.Provider value={ui}>
    <a className="skip-link" href="#main">Skip to content</a>
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <Link to="/" className={styles.brand} aria-label="GridShift"><Logo inverse /></Link>
        <nav aria-label="App">
          <ul className={styles.nav}>{nav.map(item => <li key={item.to}><SmoothNavLink to={item.to} end={item.end} className={styles.navLink}>
            {isActive(item) && pill('nav-pill')}<item.icon size={18} aria-hidden />{item.label}
            {item.label === 'Schedule' && scheduled ? <span className={styles.badge}>{scheduled}<span className="visually-hidden"> tasks placed</span></span> : null}
          </SmoothNavLink></li>)}</ul>
        </nav>
        <div className={styles.sidebarFoot}>
          {signedIn && <p className={styles.account}><span>Signed in as</span><b>{account.name}</b></p>}
          {signedIn ? <button type="button" className={styles.howButton} onClick={signOut}><LogOut size={18} aria-hidden />Sign out</button>
            : <Link to="/login" className={styles.howButton}><LogIn size={18} aria-hidden />Sign in</Link>}
          {!phone && <HomeLink />}
          <button type="button" className={styles.howButton} onClick={ui.openHowWeKnow}><CircleHelp size={18} aria-hidden />How we know</button>
        </div>
      </aside>

      <header className={styles.phoneBar}>
        <Link to="/" className={styles.brand} aria-label="GridShift"><Logo inverse /></Link>
        <div className={styles.phoneBarEnd}>{phone && <HomeLink />}{signedIn ? <button type="button" className={styles.iconButton} onClick={signOut} aria-label={`Sign out of ${account.name}`}><LogOut size={20} aria-hidden /></button>
          : <Link to="/login" className={styles.iconButton} aria-label="Sign in"><LogIn size={20} aria-hidden /></Link>}<button type="button" className={styles.iconButton} onClick={ui.openHowWeKnow} aria-label="How we know"><CircleHelp size={20} aria-hidden /></button></div>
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
  </UiContext.Provider>;
}
