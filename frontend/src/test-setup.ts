import '@testing-library/jest-dom/vitest';
import { configure } from '@testing-library/react';

// Opening the planner loads the /app section lazily; under a busy parallel test run that first load can
// take longer than testing-library's 1s default wait for findBy* queries.
configure({ asyncUtilTimeout: 4000 });

// jsdom has no layout observers. Scroll reveals (motion's whileInView) and the order-of-work graph (React Flow) need them.
class NoopObserver { observe() {} unobserve() {} disconnect() {} takeRecords() { return []; } }
globalThis.IntersectionObserver ??= NoopObserver as unknown as typeof IntersectionObserver;
globalThis.ResizeObserver ??= NoopObserver as unknown as typeof ResizeObserver;
