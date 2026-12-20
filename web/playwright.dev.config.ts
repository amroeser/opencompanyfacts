// Run specs against the already running dev server (http://localhost:3000) without starting a prod server.
import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  reporter: [['list']],
  use: { baseURL: 'http://localhost:3000', channel: 'chrome' },
  projects: [{ name: 'desktop-light', use: { ...devices['Desktop Chrome'], channel: 'chrome', viewport: { width: 1440, height: 900 } } }],
})
