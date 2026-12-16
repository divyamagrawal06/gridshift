import { useMemo } from 'react';
import { CalendarPlus, CloudUpload, ExternalLink, Upload } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button, buttonClass } from '../components/Button';
import { Skeleton } from '../components/Feedback';
import { StatusLabel } from '../components/Status';
import { HourChart } from '../features/data/HourChart';
import EsmiReportPanel from '../EsmiReportPanel';
import UpcomingCuts from '../UpcomingCuts';
import { count } from '../lib/format';
import { PageHeader, Section, pageStyles as s } from './Page';
import styles from './DataView.module.css';

function CsvButton({ label, onFile }: { label: string; onFile: (file: File) => void }) {
  return <label className={buttonClass('secondary')}>
    <Upload size={16} aria-hidden />{label}
    <input type="file" accept=".csv,text/csv" className="visually-hidden" onChange={e => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ''; }} />
  </label>;
}

export function DataView() {
  const { workflow, historical, historicalStatus, importCsv, importedCount, exportWorkspace } = useWorkspace();
  const { openOutage, openHowWeKnow } = useUi();
  const index = useMemo(() => Array.from({ length: 24 }, (_, h) => Number(workflow.historical_hourly_risk[h] ?? 0)), [workflow.historical_hourly_risk]);

  return <>
    <PageHeader title="Data" actions={<><Button icon={<CloudUpload size={16} aria-hidden />} onClick={exportWorkspace}>Export workspace</Button><CsvButton label="Import DISCOM CSV" onFile={importCsv} /></>}>
      The records behind the hour-of-day pattern, what they can tell you, and what they can’t.
    </PageHeader>

    <ul className={styles.kinds} aria-label="Kinds of information">
      <li><StatusLabel kind="historical" /><span>Past records. Context, never a forecast.</span></li>
      <li><StatusLabel kind="confirmed" /><span>Windows you confirmed. Power tasks avoid them.</span></li>
      <li><StatusLabel kind="planned" /><span>Announced windows. Advisory.</span></li>
      <li><StatusLabel kind="unknown" /><span>Everything else. Not the same as reliable.</span></li>
      <li><button type="button" className={s.linkButton} onClick={openHowWeKnow}>Read the full rules</button></li>
    </ul>

    <div className={s.stack}>
      <div className="legacy-ui"><UpcomingCuts /></div>
      <Section title="TrustBridge Foundation, Delhi" id="tb-heading" aside={<StatusLabel kind="historical">Historical, FY 2024–25</StatusLabel>}>
        <p className={s.muted}>Actual outage report CSVs from three Delhi distribution companies. Their formats and reporting coverage differ, so rows are counted as reports, not as the chance of a cut at your home.</p>
        {historicalStatus === 'loading' ? <Skeleton height={80} /> : historicalStatus === 'missing' ? <p className={s.muted}>The summary isn’t cached on this device yet. Connect once to load it.</p>
          : <dl className={styles.discoms}>{Object.entries(historical?.discoms ?? {}).map(([name, info]) => <div key={name}>
            <dt>{name}</dt><dd>{count(info.rows)}</dd>
            <dd className={styles.note}>{info.malformed_rows ? `${count(info.malformed_rows)} malformed` : info.zero_length_rows ? `${count(info.zero_length_rows)} zero-length flagged` : 'All rows parsed'}</dd>
          </div>)}<div><dt>Total</dt><dd>{count(historical?.rows ?? 0)}</dd><dd className={styles.note}>Validated rows; only aggregates are bundled</dd></div></dl>}
        <div className={styles.chartBlock}>
          <h3>Reports by start hour{importedCount ? ', including your imports' : ''}</h3>
          <HourChart index={index} />
        </div>
        <footer className={styles.foot}>
          <span>{importedCount ? `${count(importedCount)} report rows imported on this device.` : 'Raw report rows are not bundled.'}</span>
          <a href="https://github.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25" target="_blank" rel="noreferrer">Source repository <ExternalLink size={14} aria-hidden /></a>
        </footer>
      </Section>

      <EsmiReportPanel report={historical?.esmi_sample} />

      <Section title="Bring your own records" id="import-heading">
        <p className={s.muted}>Import a DISCOM export with Date, start time and end time columns. Rows stay in this browser and only shape the hour-of-day pattern; they are never treated as upcoming outages. If you know of a specific cut, add it as a window instead.</p>
        <div className={styles.importActions}>
          <CsvButton label="Choose CSV" onFile={importCsv} />
          <Button icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Add an outage window</Button>
        </div>
      </Section>
    </div>
  </>;
}
