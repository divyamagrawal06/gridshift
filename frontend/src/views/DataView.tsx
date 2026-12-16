import { useMemo } from 'react';
import { CalendarPlus, CloudUpload, ExternalLink, Upload } from 'lucide-react';
import { useWorkspace } from '../app/workspace';
import { useUi } from '../app/AppLayout';
import { Button, buttonClass } from '../components/Button';
import { Skeleton } from '../components/Feedback';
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
  const { openOutage } = useUi();
  const index = useMemo(() => Array.from({ length: 24 }, (_, h) => Number(workflow.historical_hourly_risk[h] ?? 0)), [workflow.historical_hourly_risk]);

  return <>
    <PageHeader title="Data" actions={<><Button icon={<CloudUpload size={16} aria-hidden />} onClick={exportWorkspace}>Export workspace</Button><CsvButton label="Import DISCOM CSV" onFile={importCsv} /></>}>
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

      <Section title="Bring your own records" id="import-heading">
        <p className={s.muted}>Import a CSV with date, start time and end time columns.</p>
        <div className={styles.importActions}>
          <CsvButton label="Choose CSV" onFile={importCsv} />
          <Button icon={<CalendarPlus size={16} aria-hidden />} onClick={openOutage}>Add an outage window</Button>
        </div>
      </Section>
    </div>
  </>;
}
