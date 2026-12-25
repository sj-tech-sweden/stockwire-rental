import EcPromptDialog from '@sj-tech-sweden/ui/vue/EcPromptDialog.vue'
import { numberLabels, passwordLabels } from './field-labels'

const FIELD_LABELS = { number: numberLabels, password: passwordLabels }

/**
 * Asks for one value, with the shared dialog from @sj-tech-sweden/ui:
 *   ask($q, t, { title, label, okLabel, type: 'number', field: { min: 1, integer: true } }).onOk(value => …)
 * `type` is text (default), number or password; `options` gives a choice instead. The other props of
 * EcPromptDialog pass through.
 */
export function ask($q, t, { field, ...options }) {
  return $q.dialog({
    component: EcPromptDialog,
    componentProps: {
      cancelLabel: t('app.actions.cancel'),
      field: { labels: FIELD_LABELS[options.type]?.(t), ...field },
      ...options,
    },
  })
}
