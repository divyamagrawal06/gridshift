import { Modal } from '../components/Modal';
import { StatusLabel } from '../components/Status';
import styles from './HowWeKnow.module.css';

/** Every evidence rule in one place. Other screens carry a short label and link here instead of repeating caveats. */
export function HowWeKnow({ open, onClose }: { open: boolean; onClose: () => void }) {
  return <Modal open={open} onClose={onClose} side="right" title="How we know" description="What each kind of information can and cannot tell you.">
    <div className={styles.body}>
      <section>
        <StatusLabel kind="unknown" />
        <p>GridShift has no live outage feed. Unless you have added an outage window, current and future supply is unknown, and unknown never means reliable power.</p>
      </section>
      <section>
        <StatusLabel kind="confirmed" />
        <p>A window you confirmed or simulated. Power tasks are never placed inside it. When one starts mid-task, work up to the last checkpoint is kept and the rest is replayed after power returns.</p>
      </section>
      <section>
        <StatusLabel kind="planned" />
        <p>An announced or expected window. It is advisory: power tasks are nudged away from it, not blocked.</p>
      </section>
      <section>
        <StatusLabel kind="historical" />
        <p>Past utility records give context about which hours tend to see reports. They do not describe current supply and do not forecast the next outage. Imported report rows are always treated as historical, never as upcoming or confirmed.</p>
        <dl>
          <dt>TrustBridge Foundation, Delhi</dt>
          <dd>Actual 2024–25 outage report CSVs from BRPL, BYPL and TPDDL. Formats and reporting coverage differ by DISCOM, so rows are shown as reports, not as a household outage probability. Only aggregates by hour and month are bundled; raw rows are not.</dd>
          <dt>ESMI, Aundh, Pune</dt>
          <dd>One month (March 2018) of minute-level supply readings from one location, published by Prayas Energy Group. Readings at or below 130 V count as no supply. Minutes the source reports as no data stay unknown: they are not assigned to hours. Source times have no UTC offset and are shown as given. It is a single historical sample, not a representative one, and it does not feed the scheduler.</dd>
        </dl>
      </section>
      <section>
        <StatusLabel kind="simulated" />
        <p>The policy comparison replays one scenario built from your workspace. Every policy plans from the same tasks; outage events are revealed to each only when they begin, so no policy gets future information. A confirmed outage already under way when planning starts counts as known. Results are illustrative, not measured impact on real households.</p>
      </section>
      <section>
        <h3>How the schedule is built</h3>
        <p>OR-Tools CP-SAT plans on 15-minute slots. It respects dependencies, keeps a person or machine to one task at a time, prefers higher-priority work earlier, keeps power tasks out of confirmed outages, adds a small cost for planned outages, and adds a soft cost for hours with more historical reports.</p>
      </section>
    </div>
  </Modal>;
}
