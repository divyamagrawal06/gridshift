import { act, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CountUp } from './Feedback';

describe('CountUp', () => {
  it('shows the true value even when it never animates (no IntersectionObserver, paused frames)', () => {
    render(<CountUp value={32697} />);
    expect(screen.getByText('32,697')).toBeInTheDocument();
  });

  it('lands on the true value after its timer even if animation frames never run', async () => {
    vi.useFakeTimers();
    const io = vi.fn(function (this: unknown, cb: IntersectionObserverCallback) {
      return { observe: (el: Element) => cb([{ isIntersecting: true, target: el, intersectionRatio: 1 } as unknown as IntersectionObserverEntry], this as IntersectionObserver), unobserve() {}, disconnect() {} };
    });
    vi.stubGlobal('IntersectionObserver', io);
    vi.stubGlobal('requestAnimationFrame', () => 0);
    render(<CountUp value={7} />);
    await act(async () => { vi.advanceTimersByTime(700); });
    expect(screen.getByText('7')).toBeInTheDocument();
    vi.unstubAllGlobals(); vi.useRealTimers();
  });
});
