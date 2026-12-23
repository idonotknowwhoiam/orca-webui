import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: '../tests/e2e',
  use: {
    baseURL: process.env.ORCA_TEST_ORIGIN ?? 'https://localhost',
    trace: 'retain-on-failure',
  },
})
