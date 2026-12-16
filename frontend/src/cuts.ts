// Announced power cuts: types, loading and the small calculations behind the heatmap.
const API = import.meta.env.VITE_API_BASE_URL ?? '';
const DEVICE_COPY = 'gridshift-upcoming-cuts';
const CURRENT_FOR_MS = 2 * 60 * 60_000;
const HOUR_MS = 60 * 60_000;

export type Status = 'live' | 'saved' | 'bundled';
export type Cut = { district: string; zone: string; area: string; reason: string; start: string; end: string; minutes: number; consumers: number };
export type CutDay = { date: string; status: Status; fetched_at: string; cuts: Cut[] };
export type UpcomingCutsData = { source: { name: string; url: string; coverage: string }; status: Status; fetched_at: string; skipped_rows: number; days: CutDay[] };
export type Loaded = { data: UpcomingCutsData | null; offline: boolean };
export type Cell = { district: string; hour: number; cuts: Cut[]; consumers: number };

/** Ask the API; if it cannot be reached, use the copy this device kept from last time. */
export async function loadUpcomingCuts(): Promise<Loaded> {
  try {
    const response = await fetch(`${API}/api/upcoming-cuts`, { signal: AbortSignal.timeout(20_000) });
    if (!response.ok) throw new Error(`Upcoming cuts returned ${response.status}`);
    const data = await response.json() as UpcomingCutsData;
    if (!Array.isArray(data?.days)) throw new Error('Unexpected reply');
    try { localStorage.setItem(DEVICE_COPY, JSON.stringify(data)); } catch { /* Storage can be full or blocked. */ }
    return { data, offline: false };
  } catch {
    try { return { data: JSON.parse(localStorage.getItem(DEVICE_COPY) ?? 'null') as UpcomingCutsData | null, offline: true }; }
    catch { return { data: null, offline: true }; }
  }
}

/** Days that still have a cut ahead, without cuts that have ended. */
export const currentDays = (data: UpcomingCutsData, now: number): CutDay[] => data.days
  .map(day => ({ ...day, cuts: day.cuts.filter(cut => Date.parse(cut.end) > now) }))
  .filter(day => day.cuts.length > 0);

export const isCurrent = (status: Status, fetchedAt: string, now: number) => status === 'live' && now - Date.parse(fetchedAt) <= CURRENT_FOR_MS;

/** One row per district, one cell per hour, covering only the hours that have cuts. */
export function heatmap(day: CutDay): { hours: number[]; rows: { district: string; cells: Cell[] }[] } {
  const midnight = Date.parse(`${day.date}T00:00:00+05:30`);
  const hourSpan = (cut: Cut) => [Math.floor((Date.parse(cut.start) - midnight) / HOUR_MS), Math.min(24, Math.ceil((Date.parse(cut.end) - midnight) / HOUR_MS))];
  const spans = day.cuts.map(cut => ({ cut, span: hourSpan(cut) }));
  const first = Math.min(...spans.map(({ span }) => span[0]));
  const last = Math.max(...spans.map(({ span }) => span[1]));
  const hours = Array.from({ length: last - first }, (_, index) => first + index);
  const districts = [...new Set(day.cuts.map(cut => cut.district))].sort();
  return { hours, rows: districts.map(district => ({ district, cells: hours.map(hour => {
    const cuts = spans.filter(({ cut, span }) => cut.district === district && span[0] <= hour && hour < span[1]).map(({ cut }) => cut);
    return { district, hour, cuts, consumers: cuts.reduce((sum, cut) => sum + cut.consumers, 0) };
  }) })) };
}

export const BANDS = [
  { from: 1, label: 'Under 500' }, { from: 500, label: '500–999' }, { from: 1000, label: '1,000–1,499' },
  { from: 1500, label: '1,500–1,999' }, { from: 2000, label: '2,000 or more' },
];
export const band = (consumers: number) => BANDS.filter(item => consumers >= item.from).length;

const clockParts = (iso: string) => {
  const [hour, minute] = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }).format(new Date(iso)).split(':').map(Number);
  return { text: `${hour % 12 || 12}${minute ? `:${String(minute).padStart(2, '0')}` : ''}`, half: hour < 12 ? 'AM' : 'PM' };
};
const join = (a: { text: string; half: string }, b: { text: string; half: string }) => `${a.text}${a.half === b.half ? '' : ` ${a.half}`}–${b.text} ${b.half}`;
export const timeRange = (cut: Cut) => join(clockParts(cut.start), clockParts(cut.end));
const hourParts = (hour: number) => ({ text: String(hour % 12 || 12), half: hour % 24 < 12 ? 'AM' : 'PM' });
export const hourRange = (hour: number) => join(hourParts(hour), hourParts(hour + 1));
export const hourLabel = (hour: number) => hourParts(hour);
export const dayLabel = (date: string) => new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Kolkata' }).format(new Date(`${date}T12:00:00+05:30`));
export const stampLabel = (iso: string) => { const { text, half } = clockParts(iso); return `${dayLabel(iso.slice(0, 10))}, ${text} ${half}`; };
export const count = (value: number) => value.toLocaleString('en-IN');

const SPELLINGS: Record<string, string> = { KESAHAVPURAM: 'Keshavpuram', SHALIMARBAGH: 'Shalimar Bagh' };
/** The notice is all capitals. Short codes such as "RU", "MIG" and "B4" keep them. */
export const readable = (text: string) => SPELLINGS[text] ?? text.replace(/[A-Z]+/g, (word, index: number) =>
  word === 'OF' || word === 'AND' ? word.toLowerCase() : word === 'SEC' || (word.length > 3 && /[AEIOUY]/.test(word)) ? word[0] + word.slice(1).toLowerCase() : word === 'PART' && index === 0 ? 'Part' : word);
