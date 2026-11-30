import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import EsmiReportPanel from './EsmiReportPanel';
import type { EsmiHistoricalSummary } from './types';

const report: EsmiHistoricalSummary = {
  dataset: 'ESMI observed supply-quality report',
  source_organization: 'Prayas Energy Group',
  source_url: 'https://watchyourpower.org/reports.php?location_id=130',
  location: 'Aundh- Pune',
  district: 'Pune',
  state: 'Maharashtra',
  period_start_local: '2018-03-01T00:00:00',
  period_end_local: '2018-03-31T23:59:00',
  timezone_note: 'Timezone-naive local wall-clock values.',
  total_minutes: 44_640,
  category_minutes: { normal: 43_233, low: 0, high: 0, no_supply: 27, no_data: 1_380 },
  observed_minutes: 43_260,
  unknown_minutes: 1_380,
  no_supply_minutes: 27,
  no_supply_event_count: 1,
  no_supply_events: [{ start_local: '2018-03-16T13:22:00', end_local: '2018-03-16T13:49:00', duration_minutes: 27 }],
  no_supply_minutes_by_hour_local: Object.fromEntries(Array.from({ length: 24 }, (_, hour) => [String(hour), hour === 13 ? 27 : 0])),
  minute_series_rows: 44_640,
  validation: { category_totals_match_period: true, minute_series_contiguous: true, no_supply_count_matches_series: true, unknown_periods_are_not_time_localized: true },
  semantics: 'Historical, single-location measurements only.',
  retrieved_at: '2026-11-30T17:05:08+05:30',
};

describe('ESMI evidence heatmap', () => {
  it('shows observed no-supply by hour while keeping unlocalized no-data unknown', () => {
    render(<EsmiReportPanel report={report} />);

    const heatmap = screen.getByRole('list', { name: /observed no-supply minutes by local hour/i });
    expect(within(heatmap).getAllByRole('listitem')).toHaveLength(24);
    expect(within(heatmap).getByRole('listitem', { name: '13:00, 27 observed no-supply minutes' })).toBeInTheDocument();
    expect(within(heatmap).getByRole('listitem', { name: '12:00, 0 observed no-supply minutes' })).toBeInTheDocument();
    expect(screen.getByText(/1,380 minutes with no data; their times are not localized/i)).toBeInTheDocument();
  });
});
