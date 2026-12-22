import { expect, test } from '@playwright/test'

import { base } from './helpers/session'

test.skip(({ browserName }) => browserName !== 'chromium', 'Playwright only supports service workers offline in Chromium')

test('the installed app opens without a network, and backend pages are not replaced by it', async ({ page, context }) => {
  await page.goto(`${base}/login`)
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => undefined))
  await page.reload()
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true)

  await page.goto(`${base}/docs`)
  await expect(page).toHaveTitle(/swagger/i)

  await context.setOffline(true)
  await page.goto(`${base}/login`)
  await expect(page.locator('#q-app')).not.toBeEmpty()
  await expect(page).toHaveTitle(/stockwire/i)
})
