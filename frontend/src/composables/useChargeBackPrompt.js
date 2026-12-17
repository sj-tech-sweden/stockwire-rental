import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { useReturnsStore } from '../stores/returns'
import { translateScanError } from '../utils/scan-messages'

// Ask how much to bill the customer for a missing or damaged item (the
// product's replace cost by default) and add the charge-back to the job.
export function useChargeBackPrompt() {
  const { t } = useI18n()
  const $q = useQuasar()
  const returns = useReturnsStore()

  function askChargeBack(row) {
    const item = row.device_label ? `${row.product_name || ''} ${row.device_label}`.trim() : `${row.quantity} × ${row.product_name || ''}`
    $q.dialog({
      title: t('returns.chargeBack'),
      message: row.suggested_charge
        ? t('returns.chargeBackMessage', { item })
        : t('returns.chargeBackNoReplaceCost', { item }),
      prompt: {
        model: row.suggested_charge ? String(row.suggested_charge) : '',
        type: 'number',
        label: t('returns.chargeAmount'),
        outlined: true,
        dense: true,
        isValid: value => Number(value) > 0,
      },
      cancel: t('app.actions.cancel'),
      ok: { label: t('returns.chargeBack'), color: 'primary' },
      persistent: true,
    }).onOk(async (value) => {
      try {
        const result = await returns.chargeBack(row.id, Number(value))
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
