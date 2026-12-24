import { defineConfig } from '@playwright/test'
import live from './playwright.live-auth.config'

export default defineConfig({
  ...live,
  testDir: './tests/live-native',
  reporter: 'list',
  timeout: process.env.NATIVE_REVIEW_PAUSE === '1' ? 0 : 60000,
})
