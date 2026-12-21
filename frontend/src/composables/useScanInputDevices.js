import { ref } from 'vue'
import { shouldSuppressDuplicateCameraScan } from '../utils/scan-camera'
import { createNfcReadQueue } from '../utils/scan-nfc'

const CAMERA_REPEAT_SUPPRESSION_MS = 1800

/**
 * Barcode scanning with the device camera (BarcodeDetector).
 *
 * `onCode(code)` is called for each new code; the same code seen again within
 * CAMERA_REPEAT_SUPPRESSION_MS of the last scan finishing is ignored.
 * `isActive()` and `isBusy()` let the page pause detection while it is in
 * another input mode or still processing a scan.
 */
export function useCameraScanner({ t, isActive, isBusy, onCode }) {
  const videoRef = ref(null)
  const cameraRunning = ref(false)
  const cameraError = ref('')
  let cameraStream = null
  let cameraTimer = null
  let cameraDetectInFlight = false
  let lastCameraScanCode = ''
  let lastCameraScanAt = 0

  async function startCameraScan() {
    cameraError.value = ''
    cameraRunning.value = false
    if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia)) {
      cameraError.value = t('scan.cameraApiNotSupported')
      return
    }
    if (typeof window.BarcodeDetector === 'undefined') {
      cameraError.value = t('scan.barcodeDetectionNotSupported')
      return
    }

    try {
      const fallbackFormats = ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'upc_a', 'upc_e', 'itf', 'data_matrix', 'aztec', 'pdf417']
      let formats = fallbackFormats
      try {
        const supported = await window.BarcodeDetector.getSupportedFormats()
        if (Array.isArray(supported) && supported.length) formats = supported
      } catch {
        // use fallback formats
      }
      let detector
      try {
        detector = new window.BarcodeDetector({ formats })
      } catch {
        // Fall back to no formats parameter if not supported
        detector = new window.BarcodeDetector()
      }
      cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
      const video = videoRef.value
      if (!video) {
        for (const track of cameraStream.getTracks()) track.stop()
        cameraStream = null
        return
      }
      try {
        video.srcObject = cameraStream
        await video.play()
      } catch (error) {
        for (const track of cameraStream.getTracks()) track.stop()
        cameraStream = null
        throw error
      }
      cameraRunning.value = true

      cameraTimer = setInterval(async () => {
        if (!video || !isActive() || isBusy() || cameraDetectInFlight) return
        cameraDetectInFlight = true
        try {
          const barcodes = await detector.detect(video)
          if (!cameraDetectInFlight || !isActive()) return
          if (isBusy()) return
          if (barcodes?.length) {
            const raw = String(barcodes[0].rawValue || '').trim()
            if (raw) {
              const now = Date.now()
              if (shouldSuppressDuplicateCameraScan({
                lastCode: lastCameraScanCode,
                lastAt: lastCameraScanAt,
                code: raw,
                now,
                cooldownMs: CAMERA_REPEAT_SUPPRESSION_MS,
              })) return
              lastCameraScanCode = raw
              try {
                await onCode(raw)
              } finally {
                lastCameraScanAt = Date.now()
              }
            }
          }
        } catch {
          // ignore transient detect errors
        } finally {
          cameraDetectInFlight = false
        }
      }, 450)
    } catch {
      cameraError.value = t('scan.unableStartCameraScanner')
    }
  }

  function stopCameraScan() {
    if (cameraTimer) {
      clearInterval(cameraTimer)
      cameraTimer = null
    }
    cameraDetectInFlight = false
    if (cameraStream) {
      const tracks = cameraStream.getTracks ? cameraStream.getTracks() : []
      for (const track of tracks) track.stop()
      cameraStream = null
    }
    cameraRunning.value = false
    lastCameraScanCode = ''
    lastCameraScanAt = 0
  }

  return { videoRef, cameraRunning, cameraError, startCameraScan, stopCameraScan }
}

/**
 * NFC tag scanning (Web NFC). Each tag's serial number is passed to
 * `onCode(serial)` in order, waiting while `isBusy()` is true.
 */
export function useNfcScanner({ t, isBusy, onCode }) {
  const nfcRunning = ref(false)
  const nfcError = ref('')
  let nfcReader = null
  let nfcAbort = null

  async function startNfcScan() {
    nfcError.value = ''
    nfcRunning.value = false
    if (typeof window.NDEFReader === 'undefined') {
      nfcError.value = t('scan.webNfcNotSupported')
      return
    }
    stopNfcScan()
    const controller = new AbortController()
    try {
      nfcReader = new window.NDEFReader()
      nfcAbort = controller
      const onSerial = createNfcReadQueue(async (serial) => {
        if (nfcAbort !== controller) return
        while (isBusy()) await new Promise(resolve => setTimeout(resolve, 100))
        if (nfcAbort !== controller) return
        await onCode(serial)
      })
      nfcReader.onreading = (event) => { void onSerial(event.serialNumber) }
      await nfcReader.scan({ signal: controller.signal })
      nfcRunning.value = true
    } catch {
      if (nfcAbort === controller) nfcError.value = t('scan.unableStartNfcScanner')
    }
  }

  function stopNfcScan() {
    // Dropping the reader reference does not stop the browser's NFC scan; only
    // aborting does. Without this, taps kept scanning after switching mode.
    if (nfcAbort) nfcAbort.abort()
    nfcAbort = null
    if (nfcReader) nfcReader.onreading = null
    nfcReader = null
    nfcRunning.value = false
  }

  return { nfcRunning, nfcError, startNfcScan, stopNfcScan }
}
