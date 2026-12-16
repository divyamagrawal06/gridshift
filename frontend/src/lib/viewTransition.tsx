import type { MouseEvent, ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { NavLink, useLocation, useNavigate, type NavLinkProps } from 'react-router';

type StartViewTransition = (update: () => void) => unknown;

/** Navigate inside the app with a crossfade from a snapshot of the old page, so no frame is ever blank.
 *  Falls back to an instant switch without the View Transitions API or with reduced motion. */
export function useSmoothNavigate() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  return (to: string) => (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (to === pathname) return;
    const update = () => flushSync(() => navigate(to));
    const start = (document as Document & { startViewTransition?: StartViewTransition }).startViewTransition?.bind(document);
    const reduced = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (start && !reduced) start(update); else update();
  };
}

/** A NavLink that switches pages with the smooth crossfade. */
export function SmoothNavLink({ to, children, ...rest }: Omit<NavLinkProps, 'to' | 'children'> & { to: string; children: ReactNode }) {
  const go = useSmoothNavigate();
  return <NavLink to={to} onClick={go(to)} {...rest}>{children}</NavLink>;
}
