import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'

import { confirm } from '../utils/confirm'
import { translateScanMessage } from '../utils/scan-messages'

const ASKS = ['prepacked_for_other_job', 'case_not_unpacked']

/**
 * A scan of something that is packed for another job is refused. This asks whether to take it anyway.
 * `needsTake(answer)` says if that is why; `askTake(answer)` resolves to true for a yes. Then send the
 * scan again, as a new one, with `take_prepacked: true`.
 */
export function useTakePrepacked() {
  const { t } = useI18n()
  const $q = useQuasar()

  function needsTake(answer) {
    return ASKS.includes(answer?.message_code)
  }

  function askTake(answer) {
    return new Promise(resolve => {
      confirm($q, t, {
        title: t('warehouse.prepack.takeTitle'),
        message: `${translateScanMessage(t, answer)}. ${t(`warehouse.prepack.takeQuestion.${answer.message_code}`)}`,
        okLabel: t('warehouse.prepack.takeAnyway'),
        danger: true,
      }).onOk(() => resolve(true)).onCancel(() => resolve(false))
    })
  }

  return { needsTake, askTake }
}
