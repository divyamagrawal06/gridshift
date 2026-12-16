import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // The service worker reads dist/.vite/manifest.json to precache lazily loaded chunks for offline use.
  build: { manifest: true },
  // Tests call the API at relative paths (as the BackupCard test expects), whatever a local .env.local says.
  test: { environment: 'jsdom', setupFiles: './src/test-setup.ts', env: { VITE_API_BASE_URL: '' } },
});
