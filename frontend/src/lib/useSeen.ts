import { useEffect, useState, type RefObject } from 'react';

/** True once the element has been on screen. Where IntersectionObserver is missing it is true immediately. */
export function useSeen(ref: RefObject<Element | null>, threshold = 0.12): boolean {
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node || typeof IntersectionObserver === 'undefined') { setSeen(true); return; }
    const observer = new IntersectionObserver(entries => { if (entries.some(e => e.isIntersecting)) { setSeen(true); observer.disconnect(); } }, { threshold });
    observer.observe(node);
    return () => observer.disconnect();
  }, [ref, threshold]);
  return seen;
}
