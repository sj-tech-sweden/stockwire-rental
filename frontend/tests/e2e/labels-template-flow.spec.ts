import { expect, test } from '@playwright/test'

import { changePrinter, hasBlack, plugInPrinter, takeLabels, unplugPrinter } from './helpers/label-printer'
import { apiPost, base, ensureLoggedIn, getAccessToken } from './helpers/session'

test('labels template create and apply to selected entities', async ({ page, request }) => {
  const session = await ensureLoggedIn(page)
  const token = await getAccessToken(request, session)

  const now = Date.now()
  const product = await apiPost(request, token, '/api/v1/inventory/products', {
    sku: `LBL-${now}`,
    name: `Label Product ${now}`,
    category: 'audio',
    daily_rate: '15.00',
  })

  await page.goto(`${base}/labels`)
  await page.waitForLoadState('networkidle', { timeout: 40_000 })
  await expect(page).toHaveURL(/\/labels/)
  await expect(page.getByLabel('Template name')).toBeVisible({ timeout: 20_000 })

  const templateName = `E2E Label Template ${now}`
  await page.getByLabel('Template name').fill(templateName)
  await page.getByRole('button', { name: /^Save$/i }).click()
  await expect(page.getByLabel('Template name')).toHaveValue(templateName)

  // The editor shows the label for a product, with the names of the fields and not their keys.
  const editor = page.locator('.ec-label-editor')
  await page.getByLabel('Entity').click()
  await page.getByRole('option', { name: 'Products' }).click()
  await page.getByLabel('Select one or many').fill(String(product.sku))
  await page.getByRole('option', { name: String(product.name) }).click()
  await page.keyboard.press('Escape')
  await expect(editor.locator('.ec-label-editor__image')).toContainText(String(product.sku))
  await editor.getByRole('button', { name: 'Prices' }).click()
  await editor.getByRole('button', { name: /^Daily rate/ }).click()
  const shows = editor.getByLabel('Shows')
  await expect(shows).toHaveValue('{Prices: Daily rate}')
  await shows.fill('Rent: {Prices: Daily rate} · {Category}')
  await expect(editor.locator('.ec-label-editor__image')).toContainText('Rent: 15.00 · audio')
  // White letters, a frame and a picture from the computer
  await editor.getByRole('button', { name: 'White on black' }).click()
  await editor.getByRole('button', { name: 'Box', exact: true }).click()
  await editor.locator('input[type="file"]').setInputFiles({
    name: 'hill.svg',
    mimeType: 'image/svg+xml',
    buffer: Buffer.from('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="40"><path d="M0 40L40 0l40 40z"/></svg>'),
  })
  await expect(editor.locator('.ec-label-editor__image image')).toHaveAttribute('href', /^data:image/)
  await page.getByRole('button', { name: /^Save$/i }).click()
  await expect(page.getByText('Template saved').first()).toBeVisible()

  // Saved, and opened again from the list
  await page.reload()
  await page.waitForLoadState('networkidle')
  await page.getByLabel('Template', { exact: true }).click()
  await page.getByRole('option', { name: templateName }).click()
  await expect(editor.getByRole('button', { name: 'Rent: {Prices: Daily rate} · {Category}' })).toBeVisible()

  await expect(editor.locator('.ec-label-editor__image image')).toHaveAttribute('href', /^data:image/)
  await expect(editor.getByRole('button', { name: 'Box', exact: true })).toHaveCount(2)

  // A new template from this one leaves it alone, and both are there to start from. The picture lies on the text.
  await editor.getByRole('button', { name: 'Rent: {Prices: Daily rate} · {Category}' }).focus()
  await editor.getByLabel('Shows').fill('Only {Category}')
  await page.getByRole('button', { name: 'Save as new' }).click()
  await page.getByRole('dialog').getByLabel('Template name').fill(`${templateName} copy`)
  await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByLabel('Template name')).toHaveValue(`${templateName} copy`)
  await editor.getByRole('button', { name: 'Ready-made' }).click()
  await page.getByRole('dialog').getByRole('button', { name: new RegExp(`${templateName}(?! copy)`) }).click()
  await expect(editor.getByRole('button', { name: 'Rent: {Prices: Daily rate} · {Category}' })).toBeVisible()

  // a change that isn't saved is not lost without a question
  await page.getByRole('button', { name: 'New', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click()
  await expect(editor.getByRole('button', { name: 'Rent: {Prices: Daily rate} · {Category}' })).toBeVisible()
  await page.getByRole('button', { name: 'New', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Leave without saving' }).click()
  await expect(page.getByLabel('Template name')).toHaveValue('')

  // the ready-made designs are in the list of templates too, and start a new template
  await page.getByLabel('Template', { exact: true }).fill('ready-made')
  await page.getByRole('option', { name: 'Large sign' }).click()
  await expect(page.getByLabel('Template', { exact: true })).toHaveValue('Large sign')
  await expect(page.getByLabel('Template name')).toHaveValue('')
  await expect(page.getByRole('button', { name: 'Save as new' })).toHaveCount(0)
})

test('a label for a location lists what is in it, and fits another size', async ({ page, request }) => {
  await ensureLoggedIn(page)
  const token = String(await page.evaluate(() => localStorage.getItem('sw_token')))
  const now = Date.now()
  const post = (path: string, data: object) => apiPost(request, token, `/api/v1/inventory/${path}`, data)
  const shelf = await post('zones', { code: `SH-${now}`, name: `Shelf ${now}`, zone_type: 'shelf' })
  const bin = await post('zones', { code: `BIN-${now}`, name: 'Bin', zone_type: 'bin', parent_id: shelf.id })
  const light = await post('products', { sku: `LST-${now}`, name: `Listed light ${now}`, category: 'lights' })
  const cable = await post('products', { sku: `CNT-${now}`, name: `Counted cable ${now}`, category: 'cables', tracking_mode: 'bulk' })
  await post('devices', { product_id: light.id, asset_tag: `TAG-${now}`, location_zone_id: shelf.id })
  await post(`products/${cable.id}/stock/receive`, { zone_id: bin.id, quantity: 7 })

  await page.goto(`${base}/labels?entity=location&ids=${shelf.id}`)
  const editor = page.locator('.ec-label-editor')
  await expect(editor.locator('.ec-label-editor__image')).toContainText(`Shelf ${now}`)
  await editor.getByRole('button', { name: 'Ready-made' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.locator('.q-select', { hasText: 'Label size' }).click()
  await page.getByRole('option', { name: 'The size that each one is made for' }).click()
  await dialog.getByRole('button', { name: /62 mm, any length$/ }).filter({ hasText: /List of contents(?!,)/ }).click()
  const label = editor.locator('.ec-label-editor__image')
  await expect(label).toContainText(`Listed light ${now}`)
  await expect(label).toContainText(`Counted cable ${now}`)
  await expect(label).toContainText('7')

  await editor.locator('.q-select', { hasText: 'Label size' }).click()
  await page.getByRole('option', { name: /^100 × 62 mm/ }).click()
  await expect(editor.locator('.ec-label-editor__measure')).toContainText('62 × 100 mm')
  await expect(label).toContainText(`Counted cable ${now}`)

  // the same without the quantities
  await editor.getByRole('button', { name: 'Ready-made' }).click()
  await dialog.getByRole('button', { name: /List of contents, without quantity/ }).click()
  await expect(label).toContainText(`Listed light ${now}`)
  await expect(label).not.toContainText(`${now}7Counted`)
  await editor.getByRole('button', { name: 'Parent location' }).click()
  await expect(editor.getByRole('button', { name: 'Name', exact: true })).toBeVisible()

  // saved for locations, it can be used for a case too, with the name and the contents of the case
  await page.getByLabel('Template Name').fill(`Shelf list ${now}`)
  await page.getByRole('button', { name: /^Save$/i }).click()
  await expect(page.getByText('Template saved')).toBeVisible()
  const caseProduct = await post('products', { sku: `FC-${now}`, name: `Flight case ${now}`, category: 'cases', product_type: 'case' })
  const flightCase = await post('devices', { product_id: caseProduct.id, asset_tag: `FC-${now}` })
  await post('devices', { product_id: light.id, asset_tag: `IN-${now}`, case_device_id: flightCase.id })
  await page.goto(`${base}/labels?entity=case&ids=${flightCase.id}`)
  await expect(label).toContainText(`FC-${now}`)
  await editor.getByRole('button', { name: 'Ready-made' }).click()
  await dialog.getByRole('button', { name: new RegExp(`Shelf list ${now}`) }).click()
  await expect(label).toContainText(`Flight case ${now}`)
  await expect(label).toContainText(`Listed light ${now}`)

  // a job has labels of its own, which can be saved
  const job = await apiPost(request, token, '/api/v1/jobs', { job_code: `JOB-${now}`, description: `Concert ${now}`, venue_name: 'City Hall', start_date: '2030-06-11', end_date: '2030-06-13' })
  await page.goto(`${base}/labels?entity=job&ids=${job.id}`)
  await expect(label).toContainText(`JOB-${now}`)
  await editor.getByRole('button', { name: 'Ready-made' }).click()
  await dialog.getByRole('button', { name: /Transport to a job/ }).click()
  await expect(label).toContainText('City Hall')
  await expect(label).toContainText('1 / 1')
  await page.getByLabel('Template Name').fill(`Transport ${now}`)
  await page.getByRole('button', { name: /^Save$/i }).click()
  await expect(page.getByText('Template saved')).toBeVisible()
})

test('labels are printed on a Brother printer, from the editor and from the inventory', async ({ page, request }) => {
  await plugInPrinter(page, { width: 38, length: 90 })
  // the print dialog of Firefox stops the page that opened the window until someone closes it
  await page.addInitScript(() => {
    const open = window.open.bind(window)
    window.open = (...args) => {
      const opened = open(...args)
      if (opened) opened.print = () => { opened.document.title = 'Print dialog' }
      return opened
    }
  })
  await ensureLoggedIn(page)
  // signing in once more for a token would pass the limit of tries for a minute
  const token = String(await page.evaluate(() => localStorage.getItem('sw_token')))
  const now = Date.now()
  const name = `Printed Product ${now}`
  const product = await apiPost(request, token, '/api/v1/inventory/products', {
    sku: `PRN-${now}`,
    name,
    category: 'audio',
    daily_rate: '15.00',
  })
  const template = await apiPost(request, token, '/api/v1/settings/label-templates', {
    name: `Printed ${now}`,
    entity_type: 'product',
    print_preset: '38x90',
    wide_label: true,
    canvas: { width: 1063, height: 449 },
    elements: [
      { id: 'name', kind: 'field', source: 'name', x: 24, y: 24, w: 660, h: 80, fontSize: 48 },
      { id: 'text', kind: 'text', text: 'Test label', x: 24, y: 120, w: 660, h: 60, fontSize: 36 },
      { id: 'bar', kind: 'barcode', source: 'sku', x: 24, y: 220, w: 660, h: 180 },
      { id: 'qr', kind: 'qrcode', source: 'sku', x: 740, y: 80, w: 290, h: 290 },
    ],
  })

  await page.goto(`${base}/labels?entity=product&ids=${product.id}&templateId=${template.id}`)
  await expect(page.getByLabel('Template name')).toHaveValue(`Printed ${now}`, { timeout: 20_000 })
  await page.getByRole('button', { name: 'Connect Printer' }).click()
  await expect(page.getByRole('button', { name: 'Expand "Printer"' })).toBeVisible()
  const dialog = page.getByRole('dialog')
  // It goes to the Brother printer when that is connected
  const print = async () => {
    await page.getByRole('button', { name: 'Print', exact: true }).click()
    await dialog.getByRole('button', { name: 'Print', exact: true }).click()
    await expect(dialog).toHaveCount(0)
  }
  await print()
  await expect(page.getByText('Printed 1 label')).toBeVisible()
  const [label, ...others] = await takeLabels(page)
  expect(others).toEqual([])
  expect(label.length).toBe(991) // the printable length of a DK-11218
  expect(label.every((row) => row.length === 90)).toBe(true)
  expect(hasBlack(label)).toBe(true)

  // any other printer gets the same label in a window of the browser
  const popup = page.waitForEvent('popup')
  await page.getByRole('button', { name: 'Print', exact: true }).click()
  await dialog.getByRole('button', { name: 'System printer' }).click()
  await dialog.getByRole('button', { name: 'Print', exact: true }).click()
  await expect((await popup).getByText(name)).toBeVisible()
  await expect(await popup).toHaveTitle('Print dialog')
  await (await popup).close()
  await expect(dialog).toHaveCount(0)

  // the printer's own complaint is shown
  await changePrinter(page, { error: 0x10 })
  await print()
  await expect(page.getByText(/^Errors: /).first()).toBeVisible()
  await changePrinter(page, { error: 0 })
  await takeLabels(page)

  await expect(page.getByText('Printed 1 label')).toHaveCount(0) // the messages of before are gone
  await page.getByRole('button', { name: 'Expand "Printer"' }).click()
  await page.getByText('Print calibration').click()
  await expect(page.getByText('Printed 1 label')).toBeVisible()
  expect(await takeLabels(page)).toHaveLength(1)

  // The size of the roll in the printer. The template from before the new editor becomes one in mm with that, and
  // everything on it is still there.
  await page.getByRole('button', { name: 'Expand "Printer"' }).click()
  await page.getByText('Load media from printer').click()
  await expect(page.locator('.ec-label-editor__measure')).toHaveText('90 × 38 mm')
  await expect(page.getByText('Printed 1 label')).toHaveCount(0)
  await print()
  await expect(page.getByText('Printed 1 label').first()).toBeVisible()
  const [converted] = await takeLabels(page)
  expect(converted.length).toBe(991)
  expect(hasBlack(converted)).toBe(true)

  // an unplugged printer can be connected again
  await unplugPrinter(page)
  await expect(page.getByRole('button', { name: 'Connect Printer' })).toBeVisible()

  // the same label from the list of products
  await page.goto(`${base}/inventory`)
  await page.getByPlaceholder('Search products').fill(name)
  await page.getByRole('row', { name: new RegExp(name) }).getByRole('checkbox').click()
  await page.getByRole('button', { name: 'Bulk print labels' }).click()
  // The saved templates come a moment later than the ready-made ones, and the newest is chosen then.
  await expect(dialog.getByLabel('Template')).toHaveValue(`Printed ${now}`)
  await dialog.getByLabel('Template').fill(`Printed ${now}`)
  await page.getByRole('option', { name: `Printed ${now}` }).click()
  await dialog.getByRole('button', { name: 'Connect printer' }).click()
  await dialog.getByRole('button', { name: 'Print', exact: true }).click()
  await expect(dialog).toBeHidden()
  expect(await takeLabels(page)).toEqual([label])

  // a ready-made label can be printed without saving it first, and more than once
  await page.getByRole('button', { name: 'Bulk print labels' }).click()
  await dialog.getByLabel('Template').fill('Large sign')
  await page.getByRole('option', { name: /^Large sign/ }).click()
  await expect(dialog.getByRole('alert')).toHaveCount(0)
  await dialog.getByLabel('Copies of each label').fill('2')
  await dialog.getByRole('button', { name: 'Print', exact: true }).click()
  // It is larger than the label in the printer
  await expect(page.getByText(/^The label is 100 × 62 mm, and does not fit/)).toBeVisible()
  expect(await takeLabels(page)).toEqual([])
  await changePrinter(page, { roll: { width: 62, length: 100 } })
  await dialog.getByRole('button', { name: 'Print', exact: true }).click()
  await expect(dialog).toBeHidden()
  const [first, second, ...rest] = await takeLabels(page)
  expect(rest).toEqual([])
  expect(second).toEqual(first)
})
