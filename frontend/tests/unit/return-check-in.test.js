import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { describe, expect, it } from 'vitest'

import en from '../../src/i18n/locales/en'
import sv from '../../src/i18n/locales/sv'
import { SCAN_MESSAGE_KEYS, translateScanError } from '../../src/utils/scan-messages'

function keyPaths(value, prefix = '') {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return [prefix]
  return Object.entries(value).flatMap(([key, child]) => keyPaths(child, prefix ? `${prefix}.${key}` : key))
}

function lookup(messages, path) {
  return path.split('.').reduce((node, key) => (node == null ? undefined : node[key]), messages)
}

const read = file => readFileSync(resolve(__dirname, '../..', file), 'utf8')

describe('return check-in i18n', () => {
  it('has the same keys in English and Swedish', () => {
    expect(keyPaths(sv.returns).sort()).toEqual(keyPaths(en.returns).sort())
    expect(keyPaths(sv.help.articles.returnCheckIn).sort()).toEqual(keyPaths(en.help.articles.returnCheckIn).sort())
    expect(sv.help.articles.returnCheckIn.group).toBe(en.help.articles.returnCheckIn.group)
    expect(sv.app.nav.returnFollowUps).toBeTruthy()
  })

  it('labels the charge-back transaction type and the reminder event in both languages', () => {
    expect(sv.finance.typeChargeBack).toBeTruthy()
    expect(en.finance.typeChargeBack).toBeTruthy()
    expect(sv.settings.notifications.eventReturnFollowUpOverdue).toBeTruthy()
    expect(en.settings.notifications.eventReturnFollowUpOverdue).toBeTruthy()
  })

  it('maps every check-in error code to a key that exists in both languages', () => {
    const codes = Object.entries(SCAN_MESSAGE_KEYS).filter(([, key]) => key.startsWith('returns.'))
    expect(codes.length).toBeGreaterThan(5)
    for (const [, key] of codes) {
      expect(lookup(en, key), key).toBeTypeOf('string')
      expect(lookup(sv, key), key).toBeTypeOf('string')
    }
  })

  it('translates a close refused because gear is still out', () => {
    const t = (key, params) => lookup(en, key).replace(/\{(\w+)\}/g, (_, name) => params[name])
    const error = {
      response: {
        data: {
          detail: '2 items are still out on job J-1; mark them missing or expected back later',
          message_code: 'job_items_outstanding',
          message_params: { job: 'J-1', count: 2 },
        },
      },
    }
    expect(translateScanError(t, error)).toBe('2 items are still out on job J-1; mark them missing or expected back later')
  })
})

describe('return check-in wiring', () => {
  it('reuses the packing session in return mode on /check-in/:jobId', () => {
    expect(read('src/router/index.js')).toMatch(/path: 'check-in\/:jobId', component: \(\) => import\('..\/pages\/PackingModePage.vue'\)/)
    const page = read('src/pages/PackingModePage.vue')
    expect(page).toMatch(/const isReturn = computed\(\(\) => route\.path\.startsWith\('\/check-in\/'\)\)/)
    expect(page).toMatch(/await packing\.openJob\(jobId\.value, mode\.value\)/)
    expect(page).toMatch(/<ReturnCheckInPanel :job-id="jobId"/)
  })

  it('queues check-in writes when offline', () => {
    const store = read('src/stores/returns.js')
    for (const url of ['/exceptions', '/close', '/write-off', '/release-quarantine']) {
      expect(store).toMatch(new RegExp(`queueMutation\\(\\{[\\s\\S]{0,120}${url}`))
    }
    for (const fn of ['chargeBack', 'markFound', 'saveSettings']) {
      expect(store).toMatch(new RegExp(`async function ${fn}\\([\\s\\S]{0,400}if \\(!isOnline\\(\\)\\) \\{\\s+await queueMutation`))
    }
  })
})
