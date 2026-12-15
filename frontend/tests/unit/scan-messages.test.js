import { describe, expect, it } from 'vitest'
import { createI18n } from 'vue-i18n'
import en from '../../src/i18n/locales/en.js'
import sv from '../../src/i18n/locales/sv.js'
import { SCAN_MESSAGE_KEYS, translateScanError, translateScanMessage } from '../../src/utils/scan-messages'

const lookup = (messages, key) => key.split('.').reduce((node, part) => node?.[part], messages)

function translator(locale) {
  const i18n = createI18n({ legacy: false, locale, fallbackLocale: 'en', messages: { en, sv } })
  return i18n.global.t
}

describe('scan message translation', () => {
  it('maps every backend message code to a key present in both locales', () => {
    for (const key of [...Object.values(SCAN_MESSAGE_KEYS), 'scan.caseContentsSkipped']) {
      expect(typeof lookup(en, key), `en ${key}`).toBe('string')
      expect(typeof lookup(sv, key), `sv ${key}`).toBe('string')
    }
  })

  it('shows a case scan-out with skipped contents in Swedish', () => {
    const text = translateScanMessage(translator('sv'), {
      message: 'Scanned case and contained devices out to job (1 inside skipped: already out or in maintenance)',
      message_code: 'case_scanned_out',
      message_params: { job: 'J-100', skipped: 1 },
    })
    expect(text).toBe('Case och innehåll utcheckat till jobb J-100 (1 i caset hoppades över: redan utcheckade eller på underhåll)')
  })

  it('falls back to the backend text for unknown or missing codes', () => {
    const t = translator('sv')
    expect(translateScanMessage(t, { message: 'Something new', message_code: 'brand_new' })).toBe('Something new')
    expect(translateScanMessage(t, { message: 'Device not found' })).toBe('Device not found')
    expect(translateScanMessage(t, null)).toBe('')
  })

  it('translates a scan error body by its code, else shows its detail or the fallback', () => {
    const t = translator('sv')
    const error = data => ({ response: { status: 409, data } })
    expect(translateScanError(t, error({
      detail: 'SR-1 is out on job SR-A',
      message_code: 'device_out_on_job',
      message_params: { device: 'SR-1', job: 'SR-A' },
    }))).toBe('SR-1 är ute på jobb SR-A')
    expect(translateScanError(t, error({ detail: 'Some older error' }), 'fallback')).toBe('Some older error')
    expect(translateScanError(t, error({ detail: [{ msg: 'validation' }] }), 'fallback')).toBe('fallback')
    expect(translateScanError(t, new Error('Network Error'), 'fallback')).toBe('fallback')
  })
})
