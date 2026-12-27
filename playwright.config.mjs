import { defineConfig } from '@playwright/test';

const baseURL = 'http://127.0.0.1:4173';

export default defineConfig({
  testDir: './tests/browser',
  forbidOnly: !!process.env.CI,
  // The fixture uses one database, and rollover changes the puzzle for everyone.
  workers: 1,
  use: { baseURL, locale: 'de-DE', timezoneId: 'Europe/Berlin' },
  webServer: {
    command: 'uv run --locked python -m tests.browser.server',
    url: `${baseURL}/health`,
    gracefulShutdown: { signal: 'SIGINT', timeout: 5000 },
  },
});
