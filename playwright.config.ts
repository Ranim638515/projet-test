import { defineConfig, devices } from '@playwright/test';

const webURL = process.env.WEB_URL ?? 'http://localhost:3000';
const adminURL = process.env.ADMIN_URL ?? process.env.PLAYWRIGHT_BASE_URL ?? 'http://localhost:3001';
const apiURL = process.env.API_URL ?? process.env.PLAYWRIGHT_API_URL ?? 'http://127.0.0.1:4000/api';

process.env.PLAYWRIGHT_API_URL = apiURL;

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 1,
  workers: process.env.CI ? 1 : undefined,
  timeout: 60_000,
  expect: {
    timeout: 10_000,
  },
  reporter: [
    ['list'],
    ['html', { open: 'never', outputFolder: 'playwright-report' }],
    ['json', { outputFile: 'eval/results/last-run.json' }],
  ],
  outputDir: 'test-results',
  use: {
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    trace: 'on-first-retry',
    headless: true,
  },
  projects: [
    {
      name: 'manual',
      testDir: './tests/manual/e2e',
      use: {
        ...devices['Desktop Chrome'],
        baseURL: adminURL,
      },
    },
    {
      name: 'generated-web',
      testDir: './tests/generated',
      testMatch: ['**/web/**/*.spec.ts', '**/*.web.spec.ts'],
      use: {
        ...devices['Desktop Chrome'],
        baseURL: webURL,
      },
    },
    {
      name: 'generated-admin',
      testDir: './tests/generated',
      testMatch: ['**/admin/**/*.spec.ts', '**/*.admin.spec.ts'],
      use: {
        ...devices['Desktop Chrome'],
        baseURL: adminURL,
      },
    },
    {
      name: 'generated',
      testDir: './tests/generated',
      testIgnore: ['**/web/**', '**/admin/**', '**/*.web.spec.ts', '**/*.admin.spec.ts'],
      use: {
        ...devices['Desktop Chrome'],
        baseURL: webURL,
      },
    },
  ],
});

