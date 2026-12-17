import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { motion } from 'motion/react';
import { ArrowRight, CalendarClock, House, ListChecks, PlugZap, Shuffle, TimerOff, TrendingDown, Zap } from 'lucide-react';
import './home.css';

const PLANNER_HASH = '#planner';

/** Home is shown unless the address ends in #planner, so Back, refresh and direct links all work. */
export function useHome(): boolean {
  const [onHome, setOnHome] = useState(() => window.location.hash !== PLANNER_HASH && !(window.location.hash === '' && new URLSearchParams(window.location.search).get('view') === 'live'));
  const shown = useRef(onHome);
  useEffect(() => {
    const sync = () => setOnHome(window.location.hash !== PLANNER_HASH);
    window.addEventListener('hashchange', sync);
    return () => window.removeEventListener('hashchange', sync);
  }, []);
  useLayoutEffect(() => {
    if (shown.current === onHome) return;
    shown.current = onHome;
    window.scrollTo(0, 0);
  }, [onHome]);
  return onHome;
}

export function HomeLink() {
  return <a className="gh-home-link" href="#home"><House size={15} aria-hidden="true" />Home</a>;
}

const ease = [0.2, 0.8, 0.2, 1] as const;

/** Fades and lifts its content in the first time it scrolls into view. Reduced motion is handled by MotionConfig in App. */
function Reveal({ children, delay = 0, className, as = 'div' }: { children: ReactNode; delay?: number; className?: string; as?: 'div' | 'li' }) {
  const Tag = as === 'li' ? motion.li : motion.div;
  return <Tag className={className} initial={{ opacity: 0, y: 28 }} whileInView={{ opacity: 1, y: 0 }}
    viewport={{ once: true, amount: 0.25 }} transition={{ duration: 0.6, delay, ease }}>{children}</Tag>;
}

// One arch stands for 15 minutes everywhere on this page. Lit means power is on.
const ARCH_WIDTH = 40;
const ARCH_HEIGHT = 54;
const ARCH_MINUTES = 15;

/** Simple, business-neutral motifs: a bolt, a plug and a bulb. */
function Motif({ kind }: { kind: number }) {
  if (kind === 1) return <path className="gh-motif-fill" d="M22 18 13 34h6l-1.5 11L27 28h-6.2z" />;
  if (kind === 2) return <g><path className="gh-motif-line" d="M17 18v7m6-7v7M20 38v8" /><rect className="gh-motif-fill" x="13" y="24" width="14" height="14" rx="3" /></g>;
  return <g><circle className="gh-motif-fill" cx="20" cy="28" r="8" /><rect className="gh-motif-fill" x="16.5" y="37" width="7" height="6" rx="1.5" /></g>;
}

function Arches({ minutes, offset = 0, off = false, className = '' }: { minutes: number; offset?: number; off?: boolean; className?: string }) {
  const count = minutes / ARCH_MINUTES;
  return <svg className={`gh-arches ${className}`} viewBox={`0 0 ${count * ARCH_WIDTH} ${ARCH_HEIGHT}`} aria-hidden="true" focusable="false">
    {Array.from({ length: Math.ceil(count) }, (_, i) => {
      const n = i + offset;
      return <g key={i} transform={`translate(${i * ARCH_WIDTH} 0)`}>
        {(off ? ['off', 'lit'] : ['lit']).map(state => <g key={state} className={`gh-arch gh-arch-${state} gh-arch-${n % 2 ? 'b' : 'a'}`} style={{ '--i': i } as React.CSSProperties}>
          <path className="gh-arch-shape" d="M3 54V23C3 12 14 10 20 1c6 9 17 11 17 22v31z" /><Motif kind={n % 3} />
        </g>)}
      </g>;
    })}
  </svg>;
}

type Block = { id: string; name: string; start: number; minutes: number; power?: boolean; state?: 'stopped' | 'held' };

// The example starts at 8:00 am. Times below are minutes after that.
const DAY_MINUTES = 375;
const CUT = { start: 75, minutes: 120 };
const before: Block[] = [
  { id: 'prep', name: 'Prepare', start: 0, minutes: 45 },
  { id: 'make', name: 'Machine work', start: 45, minutes: 30, power: true },
  { id: 'make2', name: 'Machine stops', start: 75, minutes: 60, state: 'stopped' },
  { id: 'pack', name: 'Pack orders', start: 135, minutes: 60, state: 'held' },
  { id: 'deliver', name: 'Deliver', start: 195, minutes: 60, state: 'held' },
  { id: 'calls', name: 'Calls', start: 255, minutes: 30, state: 'held' },
  { id: 'accounts', name: 'Accounts', start: 285, minutes: 45, state: 'held' },
];
const after: Block[] = [
  { id: 'prep', name: 'Prepare', start: 0, minutes: 45 },
  { id: 'make', name: 'Machine work', start: 45, minutes: 30, power: true },
  { id: 'calls', name: 'Calls', start: 75, minutes: 30 },
  { id: 'accounts', name: 'Accounts', start: 105, minutes: 45 },
  { id: 'make2', name: 'Finish machine work', start: 195, minutes: 60, power: true },
  { id: 'pack', name: 'Pack orders', start: 255, minutes: 60 },
  { id: 'deliver', name: 'Deliver', start: 315, minutes: 60 },
];
const clock = (minutes: number) => { const hour = 8 + Math.floor(minutes / 60); return `${hour > 12 ? hour - 12 : hour}:${String(minutes % 60).padStart(2, '0')}`; };
const place = (start: number, minutes: number) => ({ '--start': start / DAY_MINUTES, '--size': minutes / DAY_MINUTES }) as React.CSSProperties;

function Replan() {
  const [replanned, setReplanned] = useState(true);
  const blocks = replanned ? after : before;
  return <div className="gh-card gh-day">
    <div className="gh-day-bar">
      <div className="gh-toggle" role="group" aria-label="Which plan to show">
        {[false, true].map(value => <button key={String(value)} type="button" aria-pressed={replanned === value} onClick={() => setReplanned(value)}>
          {replanned === value && <motion.span layoutId="gh-toggle-pill" className="gh-toggle-pill" transition={{ type: 'spring', stiffness: 500, damping: 40 }} />}
          <span>{value ? 'After replanning' : 'Original plan'}</span>
        </button>)}
      </div>
      <div className="gh-legend"><span><i className="gh-key-power"><Zap size={14} fill="currentColor" aria-hidden="true" /></i>Needs power</span><span><i />No power needed</span><span><i className="gh-key-cut" />Power cut</span></div>
    </div>
    <div className="gh-timeline">
      <div className="gh-cut" style={place(CUT.start, CUT.minutes)}><b>No power</b></div>
      <div className="gh-hours" aria-hidden="true">{[0, 75, 195, 375].map(minute => <span key={minute} style={place(minute, 0)}>{clock(minute)}</span>)}</div>
      <ol className="gh-lane" aria-live="polite">
        {blocks.map(block => <motion.li key={block.id} layout transition={{ duration: 0.55, ease }}
          className={`gh-block ${block.power ? 'gh-block-power' : ''} ${block.state ? `gh-block-${block.state}` : ''}`} style={place(block.start, block.minutes)}>
          {block.power && <Zap size={15} fill="currentColor" aria-hidden="true" />}<span>{block.name}</span>
          <span className="gh-sr">, {clock(block.start)} to {clock(block.start + block.minutes)}{block.power ? ', needs power' : ''}{block.state === 'held' ? ', held up by the cut' : ''}</span>
        </motion.li>)}
      </ol>
    </div>
    <motion.div key={String(replanned)} className="gh-results" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease }}>
      {replanned
        ? <><div><h3>On time</h3><p>Every order is packed and delivered by 2:15 pm.</p></div><div><h3>Nothing wasted</h3><p>Calls and accounts fill the two hours without power.</p></div></>
        : <><div className="gh-bad"><h3>Stuck</h3><p>Machine work stops at 9:15 and everything after it waits.</p></div><div className="gh-bad"><h3>Idle</h3><p>Two hours pass with work that could have been done.</p></div></>}
    </motion.div>
  </div>;
}

const problems = [
  { icon: TimerOff, title: 'Work stops mid-task', text: 'A cut halts anything that runs on a machine, and there is no plan for what to do instead.' },
  { icon: Shuffle, title: 'The order falls apart', text: 'Some jobs wait on others. Moving one by hand breaks the ones that follow it.' },
  { icon: TrendingDown, title: 'Deadlines slip', text: 'By the time power is back, it can be too late to save the orders due today.' },
];

const steps = [
  { icon: ListChecks, title: 'List your work', text: 'Add your jobs, how long they take, when they are due and which need power.' },
  { icon: PlugZap, title: 'Set the order', text: 'Link the jobs that have to wait for others. You decide the order, not the app.' },
  { icon: CalendarClock, title: 'Replan on a cut', text: 'Report the cut. GridShift moves power jobs after it and fills the gap with the rest.' },
];

export default function Home() {
  return <div className="gh" id="home">
    <header className="gh-header gh-wrap">
      <a className="gh-brand" href="#home"><span><Zap size={20} fill="currentColor" aria-hidden="true" /></span>GridShift</a>
      <nav aria-label="Page sections"><a href="#problem">The problem</a><a href="#replan">Replanning</a><a href="#how">How it works</a></nav>
      <div className="gh-header-actions"><Link className="gh-signin-link" to="/login">Sign in</Link><a className="gh-button gh-button-small" href={PLANNER_HASH}>Open planner</a></div>
    </header>

    <main>
      <section className="gh-hero" aria-labelledby="gh-title">
        <motion.div className="gh-wrap gh-hero-copy" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, ease }}>
          <h1 id="gh-title"><span>The power’s gone.</span> <span>Which orders can I still deliver?</span></h1>
          <p>GridShift replans a small business’s day around power cuts, so work that needs power waits and everything else keeps moving.</p>
          <div className="gh-actions"><a className="gh-button" href={PLANNER_HASH}>Open the planner<ArrowRight size={18} aria-hidden="true" /></a><a className="gh-button gh-button-light" href="#replan">See a replan</a></div>
        </motion.div>
        <ol className="gh-strip" aria-label="Example: one working morning with a power cut">
          <li style={{ '--minutes': 75 } as React.CSSProperties}><Arches minutes={75} /><div><b>8:00, power on</b><p>Start the work that needs machines.</p></div></li>
          <li className="gh-strip-off" style={{ '--minutes': 120 } as React.CSSProperties}><Arches minutes={120} offset={5} off /><div><b>9:15, power cut</b><p>Switch to calls, packing and accounts.</p></div></li>
          <li style={{ '--minutes': 195 } as React.CSSProperties}><Arches minutes={195} offset={13} /><div><b>11:15, power back</b><p>Finish the machine work and deliver on time.</p></div></li>
        </ol>
      </section>

      <section className="gh-section gh-wrap" id="problem" aria-labelledby="gh-problem">
        <Reveal className="gh-heading"><h2 id="gh-problem">Power cuts break a small business’s day.</h2><p>Shops, workshops, tailors, print shops and kitchens plan around machines that need power. When it goes, the plan stops making sense.</p></Reveal>
        <ul className="gh-problems">
          {problems.map((p, i) => <Reveal as="li" key={p.title} delay={i * 0.1} className="gh-problem"><p.icon size={26} aria-hidden="true" /><h3>{p.title}</h3><p>{p.text}</p></Reveal>)}
        </ul>
      </section>

      <section className="gh-section gh-wrap" id="replan" aria-labelledby="gh-replan">
        <Reveal className="gh-heading"><h2 id="gh-replan">One cut, two plans.</h2><p>Switch between the plans to see how a two-hour cut is handled. Power work moves after the cut, and the gap is filled with work that doesn’t need power.</p></Reveal>
        <Reveal delay={0.1}><Replan /></Reveal>
      </section>

      <section className="gh-section gh-wrap" id="how" aria-labelledby="gh-how">
        <Reveal className="gh-heading"><h2 id="gh-how">How it works</h2></Reveal>
        <ol className="gh-steps">
          {steps.map((s, i) => <Reveal as="li" key={s.title} delay={i * 0.12}><span className="gh-step-icon"><s.icon size={22} aria-hidden="true" /></span><h3>{s.title}</h3><p>{s.text}</p></Reveal>)}
        </ol>
      </section>

      <section className="gh-section gh-wrap" aria-labelledby="gh-cta">
        <Reveal className="gh-cta"><h2 id="gh-cta">Plan tomorrow around the power you have.</h2><a className="gh-button gh-button-gold" href={PLANNER_HASH}>Open the planner<ArrowRight size={20} aria-hidden="true" /></a></Reveal>
      </section>
    </main>

    <footer className="gh-footer gh-wrap"><p>GridShift</p><p>Planning runs on AWS.</p><a href={PLANNER_HASH}>Open the planner</a></footer>
  </div>;
}
