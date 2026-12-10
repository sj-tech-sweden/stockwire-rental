import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it, vi } from 'vitest'

import { isChunkLoadError, reloadForStaleChunk } from '../../src/utils/chunk-reload'

function memoryStorage() {
  const data = new Map()
  return {
    getItem: key => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value)),
  }
}

describe('stale chunk recovery', () => {
  it('recognises failed lazy imports from each browser', () => {
    expect(isChunkLoadError(new TypeError('Failed to fetch dynamically imported module: https://x/assets/InventoryPage-abc.js'))).toBe(true)
    expect(isChunkLoadError(new TypeError('error loading dynamically imported module'))).toBe(true)
    expect(isChunkLoadError(new TypeError('Importing a module script failed.'))).toBe(true)
    expect(isChunkLoadError(new Error("'text/html' is not a valid JavaScript MIME type."))).toBe(true)
    expect(isChunkLoadError(new Error('Request failed with status code 500'))).toBe(false)
    expect(isChunkLoadError(null)).toBe(false)
  })

  it('reloads into the target page once, then stops to avoid a loop', () => {
    const storage = memoryStorage()
    const location = { assign: vi.fn(), reload: vi.fn() }

    expect(reloadForStaleChunk('/inventory', { storage, location, now: 1000 })).toBe(true)
    expect(location.assign).toHaveBeenCalledWith('/inventory')

    expect(reloadForStaleChunk('/inventory', { storage, location, now: 3000 })).toBe(false)
    expect(location.assign).toHaveBeenCalledTimes(1)

    expect(reloadForStaleChunk('/jobs', { storage, location, now: 20_000 })).toBe(true)
    expect(location.assign).toHaveBeenLastCalledWith('/jobs')
  })

  it('is wired into the router error handler', () => {
    const router = readFileSync(resolve(process.cwd(), 'src/router/index.js'), 'utf8')
    expect(router).toMatch(/router\.onError\(/)
    expect(router).toMatch(/isChunkLoadError\(error\)/)
    expect(router).toMatch(/reloadForStaleChunk\(to\?\.fullPath\)/)
  })
})
