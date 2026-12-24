import { expect, it, vi } from 'vitest'

const recognize = vi.fn()
const createWorker = vi.fn(async () => ({ recognize }))
vi.mock('tesseract.js', () => ({ createWorker }))

const line = (text, confidence = 90) => ({ text, confidence })

it('gives the lines that can be read, and loads the reader once', async () => {
  const { readText } = await import('../../src/utils/read-text')
  recognize.mockResolvedValue({ data: { blocks: [{ paragraphs: [{ lines: [line(' SN  1234\n'), line('smudge', 10), line('x')] }, { lines: [line('Model A')] }] }] } })
  expect(await readText('picture')).toEqual(['SN 1234', 'Model A'])
  recognize.mockResolvedValue({ data: { blocks: null } })
  expect(await readText('picture')).toEqual([])
  expect(createWorker).toHaveBeenCalledOnce()
  // tesseract.js gives lines only when blocks are asked for
  expect(recognize).toHaveBeenCalledWith('picture', {}, { blocks: true })
})
