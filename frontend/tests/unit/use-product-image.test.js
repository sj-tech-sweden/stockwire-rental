import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../../src/boot/axios'
import { useProductImage } from '../../src/composables/useProductImage'

vi.mock('../../src/boot/axios', () => ({
  api: { get: vi.fn() },
}))

const originalCreateObjectURL = URL.createObjectURL
const originalRevokeObjectURL = URL.revokeObjectURL

beforeEach(() => {
  api.get.mockReset()
  URL.createObjectURL = vi.fn(() => 'blob:mock')
  URL.revokeObjectURL = vi.fn()
})

afterEach(() => {
  if (originalCreateObjectURL) URL.createObjectURL = originalCreateObjectURL
  else delete URL.createObjectURL
  if (originalRevokeObjectURL) URL.revokeObjectURL = originalRevokeObjectURL
  else delete URL.revokeObjectURL
})

describe('useProductImage', () => {
  it('ignores an in-flight fetch after cleanup', async () => {
    let resolveFiles
    api.get.mockImplementation((url) => {
      if (url === '/api/v1/storage/files') {
        return new Promise((resolve) => { resolveFiles = resolve })
      }
      return Promise.resolve({ data: {} })
    })

    const { imageUrl, fetchImage, cleanup } = useProductImage()
    const pending = fetchImage(12)
    cleanup()
    resolveFiles({ data: [{ download_url: '/api/v1/storage/files/1/download' }] })
    await pending

    expect(imageUrl.value).toBe('')
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('revokes a blob URL on cleanup', () => {
    const { imageUrl, cleanup } = useProductImage()
    imageUrl.value = 'blob:one'
    cleanup()

    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:one')
    expect(imageUrl.value).toBe('')
  })
})
