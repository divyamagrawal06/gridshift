import '@testing-library/jest-dom/vitest';
import { configure } from '@testing-library/react';

// Opening the planner loads the /app section lazily; under a busy parallel test run that first load can
// take longer than testing-library's 1s default wait for findBy* queries.
configure({ asyncUtilTimeout: 4000 });
