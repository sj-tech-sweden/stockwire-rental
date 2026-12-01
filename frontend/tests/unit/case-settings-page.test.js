import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { toJobRequirementPayload } from '../../src/utils/job-requirements'
import { describe, expect, it } from 'vitest'

const settingsPage = readFileSync(
  resolve(process.cwd(), 'src/pages/SettingsPage.vue'),
  'utf8',
)

describe('case settings page wiring', () => {
  it('imports every Vue composition helper it uses', () => {
    const importLine = settingsPage.match(/import \{[^}]+\} from 'vue'/)?.[0] || ''
    expect(importLine).toContain('watch')
    expect(importLine).toContain('ref')
  })

  it('renders the structured rules editor instead of a raw JSON field', () => {
    expect(settingsPage).toContain('<CaseRulesEditor')
    expect(settingsPage).not.toMatch(/caseSettingsDraft\.rules.*type="textarea"/s)
  })
})

describe('job page case UI', () => {
  const jobPage = readFileSync(resolve(process.cwd(), 'src/pages/JobDetailPage.vue'), 'utf8')

  it('only shows the reclaimable button when there are reclaimable items', () => {
    expect(jobPage).toMatch(/q-btn v-if="hasReclaimable"[^>]*icon="recycling"/)
  })

  it('guards requirement saves against unsaved product references', () => {
    expect(jobPage).toContain('hasValidReference')
    expect(jobPage).toContain('jobs.unsavedRequirementRows')
    expect(jobPage).toContain('jobs.skippedRequirementRows')
  })
})

describe('scan page case suggestions', () => {
  const scanPage = readFileSync(resolve(process.cwd(), 'src/pages/ScanPage.vue'), 'utf8')

  it('renders the suggestion chip on workflow cards', () => {
    expect(scanPage).toContain('<CaseSuggestionChip')
  })

  it('resolves the active job after the async jobs list loads', () => {
    expect(scanPage).toMatch(/watch\(\s*\(\) => jobsStore\.jobs/)
    expect(scanPage).toContain('setActiveJob(job, { showMessage: false })')
  })
})

describe('requirement payload normalization', () => {
  it('turns invalid product ids into null instead of NaN', () => {
    expect(toJobRequirementPayload({ product_id: undefined }).product_id).toBeNull()
    expect(toJobRequirementPayload({ product_id: Number.NaN }).product_id).toBeNull()
    expect(toJobRequirementPayload({ product_id: 'abc' }).product_id).toBeNull()
    expect(toJobRequirementPayload({ product_id: 12 }).product_id).toBe(12)
  })
})
