import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { toJobRequirementPayload } from '../../src/utils/job-requirements'
import { describe, expect, it } from 'vitest'
import { scanPageSource } from './helpers/scan-page-source'

const settingsPage = readFileSync(
  resolve(process.cwd(), 'src/components/settings/SettingsCasesTab.vue'),
  'utf8',
)

describe('case settings page wiring', () => {
  it('imports every Vue composition helper it uses', () => {
    const importLine = settingsPage.match(/import \{[^}]+\} from 'vue'/)?.[0] || ''
    expect(importLine).toContain('onActivated')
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
  const scanPage = scanPageSource()

  it('renders the suggestion chip on workflow cards', () => {
    expect(scanPage).toContain('<CaseSuggestionChip')
  })

  it('renders the suggestion chip in table mode, not only grid cards', () => {
    const productCell = scanPage.match(/<template #body-cell-product="props">[\s\S]*?<\/template>/)?.[0] || ''
    expect(productCell).toContain('<CaseSuggestionChip')
  })

  it('shows more than 15 rows per page by default', () => {
    const defaults = [...scanPage.matchAll(/:pagination="\{ rowsPerPage: (\d+) \}"/g)].map((m) => Number(m[1]))
    expect(defaults.length).toBeGreaterThan(0)
    defaults.forEach((value) => expect(value).toBeGreaterThan(15))
  })

  it('resolves the active job after the async jobs list loads', () => {
    expect(scanPage).toMatch(/watch\(\s*\(\) => jobsStore\.jobs/)
    expect(scanPage).toContain('setActiveJob(job, { showMessage: false })')
  })
})

describe('case suggestion chip freshness', () => {
  const chip = readFileSync(resolve(process.cwd(), 'src/components/CaseSuggestionChip.vue'), 'utf8')

  it('refetches suggestions when the live required quantity drifts from the snapshot', () => {
    expect(chip).toContain('liveQuantity')
    expect(chip).toContain('fetchSuggestions')
    expect(chip).toContain('immediate: true')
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
