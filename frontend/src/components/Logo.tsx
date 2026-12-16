/**
 * GridShift mark: an arch (the site's 15-minute block) lit in marigold, with a bolt cut through it,
 * standing in front of the same arch drawn as an outline one step back. The block has shifted, and the power goes with it.
 */
export function LogoMark({ size = 36, inverse = false }: { size?: number; inverse?: boolean }) {
  return <svg width={size} height={size} viewBox="0 0 40 40" aria-hidden focusable="false" style={{ flex: 'none' }}>
    <defs>
      <linearGradient id="gs-mark-lit" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#ffc552" />
        <stop offset="1" stopColor="#ee6a0c" />
      </linearGradient>
    </defs>
    <rect width="40" height="40" rx="12" fill={inverse ? '#123b35' : '#0b2e29'} />
    {inverse && <rect x=".5" y=".5" width="39" height="39" rx="11.5" fill="none" stroke="rgb(255 255 255 / .14)" />}
    <path d="M8.5 31V20.5c0-4.6 3.4-6.6 6.5-10.5 3.1 3.9 6.5 5.9 6.5 10.5V31" fill="none" stroke="#3d6a5e" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M15 32V19.5c0-5 3.9-7.3 7.5-11.5 3.6 4.2 7.5 6.5 7.5 11.5V32z" fill="url(#gs-mark-lit)" />
    <path d="m23.6 14.5-4.6 8.2h3.3l-1 6.3 5-8.6h-3.4z" fill={inverse ? '#123b35' : '#0b2e29'} />
    <path d="M12 32h21" stroke="#ffb01f" strokeWidth="2" strokeLinecap="round" />
  </svg>;
}

/** Mark and wordmark: "Grid" in the text colour, "Shift" in marigold on night, saffron on paper. */
export function Logo({ inverse = false, size = 36 }: { inverse?: boolean; size?: number }) {
  return <span style={{ display: 'inline-flex', alignItems: 'center', gap: 11, fontWeight: 700, fontSize: size * 0.6, letterSpacing: '-0.03em', lineHeight: 1, color: inverse ? 'var(--on-night, #fff)' : 'var(--ink, #13201c)' }}>
    <LogoMark size={size} inverse={inverse} />
    <span>Grid<span style={{ color: inverse ? 'var(--marigold, #ffb01f)' : 'var(--saffron, #ee6a0c)' }}>Shift</span></span>
  </span>;
}
