import { defineConfig, devices } from '@playwright/test'

// override with PW_PORT when another run already uses 3217
const PORT = Number(process.env.PW_PORT ?? 3217)

export default defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  snapshotPathTemplate: '{testDir}/__screenshots__/{projectName}/{arg}{ext}',
  reporter: [['list']],
  use: { baseURL: `http://localhost:${PORT}`, channel: 'chrome', trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop-light', use: { ...devices['Desktop Chrome'], channel: 'chrome', viewport: { width: 1440, height: 900 }, colorScheme: 'light' } },
    { name: 'desktop-dark', use: { ...devices['Desktop Chrome'], channel: 'chrome', viewport: { width: 1440, height: 900 }, colorScheme: 'dark' } },
    { name: 'mobile-light', use: { ...devices['Pixel 7'], channel: 'chrome', colorScheme: 'light' } },
  ],
  webServer: {
    command: `PORT=${PORT} node .output/server/index.mjs`,
    url: `http://localhost:${PORT}/design`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
