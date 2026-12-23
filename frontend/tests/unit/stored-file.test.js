import { beforeEach, expect, it, vi } from 'vitest'

const { get } = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock('../../src/boot/axios', () => ({ api: { get } }))
import { openDocument } from '../../src/utils/stored-file'

const FILE = '/api/v1/storage/files/7/download'

beforeEach(() => {
  get.mockReset()
  window.open = vi.fn()
  URL.createObjectURL = vi.fn(() => 'blob:1')
  HTMLAnchorElement.prototype.click = vi.fn()
})

function stored(type) {
  get.mockImplementation(async url => ({ data: url === FILE ? new Blob(['x'], { type }) : { original_filename: 'proof' } }))
}

it('fetches a file in the app with the sign-in before it is opened', async () => {
  stored('application/pdf')
  await openDocument(FILE)
  expect(window.open).toHaveBeenCalledWith('blob:1', '_blank', 'noopener,noreferrer')
})

it('downloads a file that could run a script', async () => {
  stored('text/html')
  await openDocument(FILE)
  expect(window.open).not.toHaveBeenCalled()
  expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled()
})

it('opens web addresses, and nothing else', async () => {
  await openDocument('https://example.com/a.pdf')
  expect(window.open).toHaveBeenCalledWith('https://example.com/a.pdf', '_blank', 'noopener,noreferrer')
  await expect(openDocument('javascript:alert(1)')).rejects.toThrow()
  expect(get).not.toHaveBeenCalled()
})
