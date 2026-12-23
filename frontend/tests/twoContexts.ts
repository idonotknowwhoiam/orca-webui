import { test as base, type BrowserContext } from '@playwright/test'

export const test = base.extend<{ twoContexts: [BrowserContext, BrowserContext] }>({
  twoContexts: async ({ browser, baseURL }, use) => {
    const options = { baseURL, ignoreHTTPSErrors: process.env.ORCA_TEST_ALLOW_SELF_SIGNED === "1" }
    const first = await browser.newContext(options)
    const second = await browser.newContext(options)
    try {
      await use([first, second])
    } finally {
      await Promise.all([first.close(), second.close()])
    }
  },
})

export { expect } from "@playwright/test"
