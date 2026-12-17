import { useMemo, useState } from 'react';
import { CalendarPlus, ExternalLink, FileUp } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button } from '../components/Button';
import { Skeleton } from '../components/Feedback';
import { HourChart } from '../features/data/HourChart';
import EsmiReportPanel from '../EsmiReportPanel';
import UpcomingCuts from '../UpcomingCuts';
import { count } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';
import styles from './DataView.module.css';

/** A soft drop target for a CSV: click to pick a file, or drag one onto it. */
function CsvDrop({ onFile }: { onFile: (file: File) => void }) {
  const [over, setOver] = useState(false);
  return <label className={styles.drop} data-over={over}
    onDragOver={e => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
    onDrop={e => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f); }}>
    <span className={styles.dropIcon} aria-hidden><FileUp size={28} /></span>
    <b>Drop your outage CSV here</b>
    <span className={styles.cols} aria-label="Columns needed: date, start, end"><span>date</span><span>start</span><span>end</span></span>
    <small>or click to choose a file</small>
    <input type="file" accept=".csv,text/csv" className="visually-hidden" onChange={e => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ''; }} />
  </label>;
}

export function DataView() {
  const { workflow, historical, historicalStatus, importCsv, importedCount } = useWorkspace();
  const { openOutage } = useUi();
  const index = useMemo(() => Array.from({ length: 24 }, (_, h) => Number(workflow.historical_hourly_risk[h] ?? 0)), [workflow.historical_hourly_risk]);

  return <>
    <PageHeader title="Data">
      Past outage records and announced cuts.
    </PageHeader>

    <div className={s.stack}>
      <div className="legacy-ui"><UpcomingCuts /></div>
      <Section title="TrustBridge Foundation, Delhi" id="tb-heading">
        {historicalStatus === 'loading' ? <Skeleton height={80} /> : historicalStatus === 'missing' ? <p className={s.muted}>The summary isn’t cached on this device yet. Connect once to load it.</p>
          : <dl className={styles.discoms}>{Object.entries(historical?.discoms ?? {}).map(([name, info]) => <div key={name}>
            <dt>{name}</dt><dd>{count(info.rows)}</dd>
          </div>)}<div><dt>Total</dt><dd>{count(historical?.rows ?? 0)}</dd></div></dl>}
        <div className={styles.chartBlock}>
          <h3>Outage reports by start hour</h3>
          <HourChart index={index} />
        </div>
        <footer className={styles.foot}>
          <span>{importedCount ? `${count(importedCount)} rows imported` : ''}</span>
          <a href="https://github.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25" target="_blank" rel="noreferrer">Source repository <ExternalLink size={14} aria-hidden /></a>
        </footer>
      </Section>

      <EsmiReportPanel report={historical?.esmi_sample} />

      <Section title="Add your own records" id="import-heading">
        <CsvDrop onFile={importCsv} />
        <div className={styles.or}><Button variant="ghost" icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Or add one cut by hand</Button></div>
      </Section>
    </div>
  </>;
}
