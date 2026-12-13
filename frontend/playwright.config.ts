import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 60_000,
  retries: 0,
  use: {
    baseURL: process.env.VOLTIQ_WEB_URL ?? 'http://127.0.0.1:5173',
    ...(process.env.CI ? {} : { channel: 'msedge' }),
    headless: true,
  },
});
