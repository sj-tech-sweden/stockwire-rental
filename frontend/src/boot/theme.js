import { applyThemeMode, readThemeMode } from '../utils/theme'

export default () => {
  applyThemeMode(readThemeMode())

  window.matchMedia?.('(prefers-color-scheme: dark)').addEventListener?.('change', () => {
    if (readThemeMode() === 'auto') applyThemeMode('auto')
  })
}
