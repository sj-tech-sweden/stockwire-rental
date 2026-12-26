import type { Page } from '@playwright/test'

// A Brother QL-560 that is not there: the app connects to it over USB, it says which roll is loaded and it keeps what
// is sent to it.
type PretendPrinter = { roll: { width: number; length: number }; error: number; sent: number[]; unplug: () => void }

/** Call this before the page opens. `length` 0 is a continuous roll. */
export async function plugInPrinter(page: Page, roll: { width: number; length: number }) {
  await page.addInitScript((loaded) => {
    const listeners = new Set<(event: object) => void>()
    const waiting: Array<(result: object) => void> = []
    const endpoints = [
      { direction: 'out', endpointNumber: 2, packetSize: 64 },
      { direction: 'in', endpointNumber: 1, packetSize: 64 },
    ]
    const state = { roll: loaded, error: 0, sent: [] as number[], unplug: () => {} }
    const device = {
      vendorId: 0x04f9,
      productId: 0x2027,
      productName: 'QL-560',
      configuration: { configurationValue: 1, interfaces: [{ interfaceNumber: 0, alternate: { endpoints } }] },
      open: async () => {},
      claimInterface: async () => {},
      releaseInterface: async () => {},
      close: async () => {},
      transferIn: () => new Promise((resolve) => waiting.push(resolve)),
      async transferOut(_endpoint: number, data: Uint8Array) {
        const bytes = [...data]
        if (bytes.join() !== '27,105,83') {
          for (const byte of bytes) state.sent.push(byte)
          return
        }
        // ESC i S asks for the status
        const status = new Uint8Array(32)
        status[9] = state.error
        status[10] = state.roll.width
        status[11] = state.roll.length ? 0x0b : 0x0a
        status[17] = state.roll.length
        waiting.shift()?.({ data: new DataView(status.buffer) })
      },
    }
    state.unplug = () => listeners.forEach((listener) => listener({ device }))
    Object.assign(window, { pretendPrinter: state })
    Object.defineProperty(navigator, 'usb', {
      value: {
        requestDevice: async () => device,
        addEventListener: (_type: string, listener: (event: object) => void) => listeners.add(listener),
        removeEventListener: (_type: string, listener: (event: object) => void) => listeners.delete(listener),
      },
    })
  }, roll)
}

/** Changes something about the printer while the page is open, such as `{ error: 1 }` for an empty roll. */
export const changePrinter = (page: Page, change: { roll?: { width: number; length: number }; error?: number }) =>
  page.evaluate((values) => {
    Object.assign((window as unknown as { pretendPrinter: PretendPrinter }).pretendPrinter, values)
  }, change)

export const unplugPrinter = (page: Page) =>
  page.evaluate(() => (window as unknown as { pretendPrinter: PretendPrinter }).pretendPrinter.unplug())

/** The labels that were sent since the last time, each as its rows of 90 bytes (8 dots in a byte, 1 is black). */
export async function takeLabels(page: Page): Promise<number[][][]> {
  const sent = await page.evaluate(() => {
    const { pretendPrinter } = window as unknown as { pretendPrinter: PretendPrinter }
    return pretendPrinter.sent.splice(0)
  })
  const labels: number[][][] = []
  let rows: number[][] = []
  // the length of each command `ESC i ?` that this model knows; it would stop at any other
  const commands: Record<number, number> = { 0x53: 3, 0x7a: 13, 0x4d: 4, 0x41: 4, 0x4b: 4, 0x64: 5 }
  for (let i = 0; i < sent.length; ) {
    if (sent[i] === 0) i += 1
    else if (sent[i] === 0x1b && sent[i + 1] === 0x40) i += 2
    else if (sent[i] === 0x1b && commands[sent[i + 2]]) i += commands[sent[i + 2]]
    else if (sent[i] === 0x67) {
      rows.push(sent.slice(i + 3, i + 3 + sent[i + 2]))
      i += 3 + sent[i + 2]
    } else if (sent[i] === 0x1a || sent[i] === 0x0c) {
      labels.push(rows)
      rows = []
      i += 1
    } else throw new Error(`A QL-560 does not know the byte 0x${sent[i].toString(16)} at ${i}`)
  }
  return labels
}

export const hasBlack = (rows: number[][]) => rows.some((row) => row.some((byte) => byte !== 0))
