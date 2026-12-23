import { test as base, type BrowserContext } from '@playwright/test'

export const test = base.extend<{ twoContexts: [BrowserContext, BrowserContext] }>({
  twoContexts: async ({ browser, baseURL }, use) => {
    const first = await browser.newContext({ baseURL })
    const second = await browser.newContext({ baseURL })
    try {
      await use([first, second])
    } finally {
      await Promise.all([first.close(), second.close()])
    }
  },
})
