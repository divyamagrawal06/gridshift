import type { Outage } from './types';

export type ReportRow = Record<string, string | undefined>;

export function reportRowsToOutages(rows: ReportRow[], filename: string, now = Date.now()): Outage[] {
  const records: Outage[] = [];
  for (const [index, row] of rows.entries()) {
    const date = row.Date?.trim();
    const from = row.Outage_Start_Time ?? row.Start_Time ?? row.From_Time;
    const to = row.Outage_End_Time ?? row.End_Time ?? row.To_Time;
    if (!date || !from || !to) continue;
    const [day, month, year] = date.split('-').map(Number);
    const [startHour, startMinute] = from.split(':').map(Number);
    const [endHour, endMinute] = to.split(':').map(Number);
    if (![day, month, year, startHour, startMinute, endHour, endMinute].every(Number.isFinite) || month < 1 || month > 12 || day < 1 || day > 31) continue;
    const datePrefix = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    const start = new Date(`${datePrefix}T${from}:00+05:30`);
    const end = new Date(`${datePrefix}T${to}:00+05:30`);
    if (end <= start) end.setDate(end.getDate() + 1);
    records.push({ id: `history-${now}-${index}`, start: start.toISOString(), end: end.toISOString(), status: 'historical', source: `Imported report · ${filename}`, scope: row.Grid_Name ?? row.Division ?? row.Zone ?? 'Delhi', reason: row.Reason_for_Outage ?? row.Main_Reason ?? row.Reason });
  }
  return records;
}
