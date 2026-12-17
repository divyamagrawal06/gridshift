import './logo.css';

/** An annular sector: one 2-hour slice of the day's ring. */
function slice(i: number, count: number, rIn: number, rOut: number, gapDeg: number, shift = 0) {
  const step = 360 / count;
  const a0 = ((i * step + gapDeg / 2 - 90) * Math.PI) / 180;
  const a1 = (((i + 1) * step - gapDeg / 2 - 90) * Math.PI) / 180;
  const mid = (a0 + a1) / 2;
  const dx = Math.cos(mid) * shift, dy = Math.sin(mid) * shift;
  const p = (r: number, a: number) => `${(20 + dx + Math.cos(a) * r).toFixed(2)} ${(20 + dy + Math.sin(a) * r).toFixed(2)}`;
  return `M${p(rOut, a0)}A${rOut} ${rOut} 0 0 1 ${p(rOut, a1)}L${p(rIn, a1)}A${rIn} ${rIn} 0 0 0 ${p(rIn, a0)}Z`;
}

const COUNT = 12;
/** Slices lit by power in the resting mark, and the one that has shifted out of the ring. */
const LIT = new Set([9, 10, 11, 1, 2]);
const SHIFTED = 0;

/**
 * GridShift mark: the day as a ring of twelve blocks. Most run on power (marigold); one block has
 * shifted out of the ring, the way GridShift moves work out of a power cut. On hover the light runs
 * round the ring and the shifted block slides back into place.
 */
export function LogoMark({ size = 36, tone = 'dark' }: { size?: number; tone?: 'dark' | 'light' }) {
  return <svg className="gs-mark" data-tone={tone} width={size} height={size} viewBox="-1 -1 42 42" aria-hidden focusable="false">
    {Array.from({ length: COUNT }, (_, i) => i === SHIFTED ? null
      : <path key={i} className="gs-slice" data-lit={LIT.has(i)} style={{ '--i': i } as React.CSSProperties} d={slice(i, COUNT, 9.5, 17.5, 7)} />)}
    <path className="gs-slice gs-shifted" d={slice(SHIFTED, COUNT, 9.5, 17.5, 7, 3.2)} />
    <path className="gs-bolt" d="m21.4 13.2-5 8.1h3.5l-1.3 5.5 5-8h-3.5z" />
  </svg>;
}

/** Mark and wordmark. The wordmark is set in the display serif, with "shift" in the accent colour. */
export function Logo({ size = 34, tone = 'dark', showName = true }: { size?: number; tone?: 'dark' | 'light'; showName?: boolean }) {
  return <span className="gs-logo" data-tone={tone}>
    <LogoMark size={size} tone={tone} />
    {showName && <span className="gs-word" style={{ fontSize: size * 0.72 }}>grid<em>shift</em></span>}
  </span>;
}
