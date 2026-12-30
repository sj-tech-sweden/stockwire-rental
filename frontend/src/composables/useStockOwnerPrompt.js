import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { ask } from '../utils/ask'
import { ownerOptions } from '../utils/bulk-stock'

// Asks whose units are meant, when several owners have some. Resolves with the owner to send, null
// when there is nothing to choose, or undefined when the person cancelled.
export function useStockOwnerPrompt() {
  const $q = useQuasar()
  const { t } = useI18n()

  function askStockOwner(owners, title) {
    if (!(owners?.length > 1)) return Promise.resolve(null)
    return new Promise(resolve => {
      ask($q, t, {
        title,
        label: t('bulkStock.whoseUnits'),
        okLabel: t('app.actions.continue'),
        options: ownerOptions(t, owners),
      }).onOk(resolve).onDismiss(() => resolve(undefined))
    })
  }

  return { askStockOwner }
}
