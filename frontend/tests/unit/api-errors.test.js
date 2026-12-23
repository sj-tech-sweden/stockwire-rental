import { describe, expect, it } from 'vitest'
import { i18n } from '../../src/i18n'
import { datesReversed, withReadableDetail } from '../../src/utils/api-errors'

const t = (key, params) => i18n.global.t(key, params, { locale: 'en' })
const textOf = data => withReadableDetail(t, { response: { data } }).response.data.detail

describe('input errors from the server', () => {
  it('names the field whose value is taken', () => {
    const data = { detail: 'Job code is already in use', message_code: 'value_taken', message_params: { field: 'job_code' } }
    expect(textOf(data)).toBe('Job code is already in use. Choose another one.')
    expect(withReadableDetail((key, params) => i18n.global.t(key, params, { locale: 'sv' }), { response: { data } }).response.data.detail)
      .toContain('används redan')
  })

  it('explains the dates and the status', () => {
    expect(textOf({ detail: 'x', message_code: 'dates_reversed' })).toBe('The end date is before the start date.')
    expect(textOf({ detail: 'x', message_code: 'invalid_status' })).toBe('That status does not exist.')
  })

  it('explains what the database could not save', () => {
    expect(textOf({ detail: 'x', message_code: 'value_missing', message_params: { field: 'start_date' } })).toBe('Start date is required.')
    expect(textOf({ detail: 'x', message_code: 'value_not_storable' })).toContain('cannot be saved')
    expect(textOf({ detail: 'x', message_code: 'reference_missing' })).toContain('does not exist')
  })

  it('turns a list of validation errors into one text', () => {
    const detail = [
      { type: 'greater_than_equal', loc: ['body', 'daily_rate'], msg: 'x', ctx: { ge: 0 } },
      { type: 'missing', loc: ['body', 'sku'], msg: 'Field required' },
      { type: 'int_parsing', loc: ['body', 0, 'some_field'], msg: 'Input should be an integer' },
    ]
    expect(textOf({ detail })).toBe('Daily rate must be 0 or more.; SKU is required.; Some field: Input should be an integer')
  })

  it('leaves every other error alone', () => {
    expect(textOf({ detail: 'Job not found' })).toBe('Job not found')
    expect(textOf({ detail: 'x', message_code: 'device_on_job' })).toBe('x')
    const offline = new Error('Network Error')
    expect(withReadableDetail(t, offline)).toBe(offline)
  })
})

it('knows when an end date comes before the start date', () => {
  expect(datesReversed('2026-05-02', '2026-05-01')).toBe(true)
  expect(datesReversed('2026-05-02', '2026-05-02')).toBe(false)
  expect(datesReversed('2026-05-02', null)).toBe(false)
})
