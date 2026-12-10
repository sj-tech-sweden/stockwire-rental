import { shouldSuppressDuplicateCameraScan } from './scan-camera'

// NFC reads arrive whenever a tag is tapped. Run them one after another so a
// tap during a save waits its turn instead of being dropped, and ignore the
// same tag read again within the cooldown (one tap often reads twice).
export function createNfcReadQueue(run, { cooldownMs = 1800, now = () => Date.now() } = {}) {
  let chain = Promise.resolve()
  let lastCode = ''
  let lastAt = 0
  return function onSerial(serial) {
    const code = String(serial || '').trim()
    if (!code) return chain
    const at = now()
    if (shouldSuppressDuplicateCameraScan({ lastCode, lastAt, code, now: at, cooldownMs })) return chain
    lastCode = code
    lastAt = at
    chain = chain.then(() => run(code)).catch(() => {})
    return chain
  }
}
