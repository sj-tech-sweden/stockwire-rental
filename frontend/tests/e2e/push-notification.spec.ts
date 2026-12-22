import { chromium, expect, test } from '@playwright/test'

import { base } from './helpers/session'

test.skip(({ browserName }) => browserName !== 'chromium', 'Only Chromium can deliver a test push')

test('a push message shows a notification', async () => {
  // Playwright's default headless shell refuses all notifications. The full browser shows them.
  const browser = await chromium.launch({ channel: 'chromium' })
  const context = await browser.newContext()
  const page = await context.newPage()
  await context.grantPermissions(['notifications'], { origin: base })
  const cdp = await context.newCDPSession(page)
  let registrationId = ''
  cdp.on('ServiceWorker.workerRegistrationUpdated', ({ registrations }) => {
    registrationId = registrations[0]?.registrationId ?? registrationId
  })
  await cdp.send('ServiceWorker.enable')
  await page.goto(`${base}/login`)
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => undefined))
  await expect.poll(() => registrationId).not.toBe('')

  await cdp.send('ServiceWorker.deliverPushMessage', {
    origin: base,
    registrationId,
    data: JSON.stringify({ title: 'Return overdue: JOB-1', body: 'Two items', url: '/jobs/1' }),
  })

  const shown = () => page.evaluate(async () => {
    const registration = await navigator.serviceWorker.ready
    return (await registration.getNotifications()).map(({ title, body, data }) => ({ title, body, url: data.url }))
  })
  await expect.poll(shown).toEqual([{ title: 'Return overdue: JOB-1', body: 'Two items', url: '/jobs/1' }])
  await browser.close()
})
