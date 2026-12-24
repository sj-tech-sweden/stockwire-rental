import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useReturnsStore } from '../stores/returns'
import { ask } from '../utils/ask'
import { translateScanError } from '../utils/scan-messages'

// Ask how much to bill the customer for a missing or damaged item (the
// product's replace cost by default) and add the charge-back to the job.
export function useChargeBackPrompt() {
  const { t } = useI18n()
  const $q = useQuasar()
  const returns = useReturnsStore()

  function askChargeBack(row) {
    const item = row.device_label ? `${row.product_name || ''} ${row.device_label}`.trim() : `${row.quantity} × ${row.product_name || ''}`
    ask($q, t, {
      title: t('returns.chargeBack'),
      message: row.suggested_charge
        ? t('returns.chargeBackMessage', { item })
        : t('returns.chargeBackNoReplaceCost', { item }),
      label: t('returns.chargeAmount'),
      okLabel: t('returns.chargeBack'),
      type: 'number',
      initial: row.suggested_charge ? Number(row.suggested_charge) : undefined,
      field: { min: 0.01, decimals: 2 },
    }).onOk(async (amount) => {
      try {
        const result = await returns.chargeBack(row.id, amount)
        $q.notify({
          type: result.queued ? 'info' : 'positive',
          message: result.queued ? t('warehouse.packing.savedOffline') : t('returns.chargeBackAdded'),
        })
      } catch (error) {
        $q.notify({ type: 'negative', message: translateScanError(t, error, error.message) })
      }
    })
  }

  return { askChargeBack }
}
