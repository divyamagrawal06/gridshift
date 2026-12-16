import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { House, Phone, Zap } from 'lucide-react';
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

// One arch stands for 15 minutes everywhere on this page. Lit means power is on.
const ARCH_WIDTH = 40;
const ARCH_HEIGHT = 54;
const ARCH_MINUTES = 15;

function Motif({ kind }: { kind: number }) {
  if (kind === 1) return <path className="gh-motif-fill" d="M22 18 13 34h6l-1.5 11L27 28h-6.2z" />;
  if (kind === 2) return <g><path className="gh-motif-fill" d="M10 42v-6.5c-3-5 1.5-10.5 10-10.5s13 5.5 10 10.5V42z" /><path className="gh-motif-cut" d="m15 29 2.5 5m2.5-6 2.5 5m2-4.5 2 4" /></g>;
  return <g><path className="gh-motif-line" d="M20 46V22" /><path className="gh-motif-fill" d="M20 15c3 3 3 6 0 9-3-3-3-6 0-9zm1 15c.5-4 2.5-6 6.5-6.5 0 4-2 6.5-6.5 6.5zm-2 0c-.5-4-2.5-6-6.5-6.5 0 4 2 6.5 6.5 6.5zm2 9c.5-4 2.5-6 6.5-6.5 0 4-2 6.5-6.5 6.5zm-2 0c-.5-4-2.5-6-6.5-6.5 0 4 2 6.5 6.5 6.5z" /></g>;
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

type Block = { name: string; start: number; minutes: number; power?: boolean; state?: 'stopped' | 'held' };

// The example starts at 8:00 am. Times below are minutes after that.
const DAY_MINUTES = 375;
const CUT = { start: 75, minutes: 120 };
const morningPlan: Block[] = [
  { name: 'Prep dough', start: 0, minutes: 45 },
  { name: 'Bake', start: 45, minutes: 30, power: true },
  { name: 'Oven stops', start: 75, minutes: 60, state: 'stopped' },
  { name: 'Pack orders', start: 135, minutes: 60, state: 'held' },
  { name: 'Deliver', start: 195, minutes: 60, state: 'held' },
  { name: 'Messages', start: 255, minutes: 30, state: 'held' },
  { name: 'Accounts', start: 285, minutes: 45, state: 'held' },
];
const newPlan: Block[] = [
  { name: 'Prep dough', start: 0, minutes: 45 },
  { name: 'Bake', start: 45, minutes: 30, power: true },
  { name: 'Messages', start: 75, minutes: 30 },
  { name: 'Accounts', start: 105, minutes: 45 },
  { name: 'Finish baking', start: 195, minutes: 60, power: true },
  { name: 'Pack orders', start: 255, minutes: 60 },
  { name: 'Deliver', start: 315, minutes: 60 },
];
const clock = (minutes: number) => { const hour = 8 + Math.floor(minutes / 60); return `${hour > 12 ? hour - 12 : hour}:${String(minutes % 60).padStart(2, '0')}`; };
const place = (start: number, minutes: number) => ({ '--start': start / DAY_MINUTES, '--size': minutes / DAY_MINUTES }) as React.CSSProperties;

function Lane({ title, blocks }: { title: string; blocks: Block[] }) {
  return <div className="gh-lane"><h3>{title}</h3><ol>
    {blocks.map(block => <li key={block.start} className={`gh-block ${block.power ? 'gh-block-power' : ''} ${block.state ? `gh-block-${block.state}` : ''}`} style={place(block.start, block.minutes)}>
      {block.power && <Zap size={17} fill="currentColor" aria-hidden="true" />}<span>{block.name}</span>
      <span className="gh-sr">, {clock(block.start)} to {clock(block.start + block.minutes)}{block.power ? ', needs power' : ''}{block.state === 'held' ? ', held up because the baking is not finished' : ''}</span>
    </li>)}
  </ol></div>;
}

export default function Home() {
  const phone = import.meta.env.VITE_DEMO_PHONE?.trim();
  return <div className="gh" id="home">
    <header className="gh-header gh-wrap">
      <a className="gh-brand" href="#home"><span><Zap size={20} fill="currentColor" aria-hidden="true" /></span>GridShift</a>
      <nav aria-label="Page sections"><a href="#asha">Example</a><a href="#how">How it works</a><a href="#phone">Phone agent</a></nav>
      <a className="gh-button gh-button-small" href={PLANNER_HASH}>Open planner</a>
    </header>

    <main>
      <section className="gh-hero" aria-labelledby="gh-title">
        <div className="gh-wrap gh-hero-copy">
          <h1 id="gh-title"><span>The power’s gone.</span> <span>Which orders can I still deliver?</span></h1>
          <p>GridShift replans a small shop’s day around a power cut. See what to do now, what can wait and how to save the rest.</p>
          <div className="gh-actions"><a className="gh-button" href={PLANNER_HASH}>Open the planner</a><a className="gh-button gh-button-light" href="#phone"><Phone size={19} aria-hidden="true" />Try the phone agent</a></div>
        </div>
        <ol className="gh-strip" aria-label="Example: one morning at a small bakery">
          <li style={{ '--minutes': 75 } as React.CSSProperties}><Arches minutes={75} /><div><b>8:00, power on</b><p>Prep the dough and start baking.</p></div></li>
          <li className="gh-strip-off" style={{ '--minutes': 120 } as React.CSSProperties}><Arches minutes={120} offset={5} off /><div><b>9:15, power cut</b><p>Answer messages and do the accounts.</p></div></li>
          <li style={{ '--minutes': 195 } as React.CSSProperties}><Arches minutes={195} offset={13} /><div><b>11:15, power back</b><p>Finish baking, pack and deliver. The orders still go out on time.</p></div></li>
        </ol>
        <p className="gh-wrap gh-note gh-strip-note">Example day at a small bakery. Each arch is 15 minutes.</p>
      </section>

      <section className="gh-section gh-wrap" aria-labelledby="gh-problem">
        <div className="gh-heading"><h2 id="gh-problem">Delhi’s power utilities reported 32,697 outages in 2024–25.</h2><p>About 35% were planned shutdowns. A typical one lasted most of a morning.</p></div>
        <div className="gh-card gh-outages">
          <dl>
            <div><dt>Planned shutdowns</dt><dd><b>3.6 hours</b> median</dd><Arches minutes={216} off className="gh-still" /></div>
            <div><dt>Unplanned outages</dt><dd><b>46 minutes</b> median</dd><Arches minutes={46} off className="gh-still" /></div>
          </dl>
          <p className="gh-note">Each dark arch is 15 minutes without power. These are outages reported by the utilities, not counts per household. One utility’s data covers only April to August 2024.</p>
        </div>
      </section>

      <section className="gh-section gh-wrap" id="asha" aria-labelledby="gh-asha">
        <div className="gh-heading"><h2 id="gh-asha">Asha runs a small bakery. At 9:15 the power goes.</h2><p>What’s the cheapest way to save the rest of her day? Here it costs nothing: do the messages and accounts during the cut, then finish baking.</p></div>
        <div className="gh-card gh-day">
          <div className="gh-legend"><span><i className="gh-key-power"><Zap size={14} fill="currentColor" aria-hidden="true" /></i>Needs power</span><span><i />No power needed</span><span><i className="gh-key-cut" />Power cut</span></div>
          <div className="gh-timeline">
            <div className="gh-cut" style={place(CUT.start, CUT.minutes)}><b>No power</b></div>
            <div className="gh-hours" aria-hidden="true">{[0, 75, 195, 315, 375].map(minute => <span key={minute} style={place(minute, 0)}>{clock(minute)}</span>)}</div>
            <div className="gh-lanes"><Lane title="Morning plan" blocks={morningPlan} /><Lane title="New plan" blocks={newPlan} /></div>
          </div>
          <div className="gh-results">
            <div><h3>On time</h3><p>Online orders are out by 2:15 pm. They are due by 5 pm.</p></div>
            <div><h3>At risk</h3><p>The bread due at 1 pm, if power is not back by noon.</p></div>
          </div>
          <p className="gh-note">This is an example with made-up times. Your plan uses your own jobs and deadlines.</p>
        </div>
      </section>

      <section className="gh-section gh-wrap" id="how" aria-labelledby="gh-how">
        <div className="gh-heading"><h2 id="gh-how">How it works</h2></div>
        <ol className="gh-steps">
          <li><h3>Tell it your day</h3><p>List the jobs, how long they take, when they are due and which ones need power.</p></li>
          <li><h3>Report the cut</h3><p>Say when the power went and when you expect it back.</p></li>
          <li><h3>Get the new plan</h3><p>See what to do now, what waits, and which orders are at risk.</p></li>
        </ol>
      </section>

      <section className="gh-section gh-wrap" id="phone" aria-labelledby="gh-phone">
        <div className="gh-phone">
          <div><h2 id="gh-phone">No app needed. Just call.</h2><p>Tell the phone agent the power has gone, in Hindi or English. It tells you what to do next.</p>
            {phone ? <a className="gh-button gh-button-gold" href={`tel:${phone.replace(/[^+\d]/g, '')}`}><Phone size={24} aria-hidden="true" />{phone}</a> : <p className="gh-phone-demo"><Phone size={24} aria-hidden="true" />Phone demo</p>}
          </div>
          <figure><figcaption>Example call</figcaption><p className="gh-says-caller"><b>Asha</b><span lang="hi-Latn">Bijli chali gayi.</span></p><p><b>GridShift</b><span>Answer your messages now. Finish baking when the power is back.</span></p></figure>
        </div>
      </section>
    </main>

    <footer className="gh-footer gh-wrap"><p>GridShift</p><p>Planning runs on AWS. Voice by Sarvam AI.</p><a href={PLANNER_HASH}>Open the planner</a></footer>
  </div>;
}
