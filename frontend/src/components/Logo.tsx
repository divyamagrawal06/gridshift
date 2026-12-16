import { Zap } from 'lucide-react';

/** The brand as the home page draws it (PR #4): a night tile with a marigold bolt, then the name. */
export function Logo({ inverse = false }: { inverse?: boolean }) {
  return <span style={{ display: 'inline-flex', alignItems: 'center', gap: 11, fontWeight: 650, fontSize: 21, letterSpacing: '-0.02em', color: inverse ? 'var(--on-night)' : 'var(--ink)' }}>
    <span aria-hidden style={{ display: 'grid', placeItems: 'center', width: 36, height: 36, borderRadius: 12, background: inverse ? 'var(--night-2)' : 'var(--night)', color: 'var(--marigold)', boxShadow: inverse ? 'inset 0 0 0 1px rgb(255 255 255 / .12)' : undefined }}>
      <Zap size={18} fill="currentColor" />
    </span>
    GridShift
  </span>;
}
