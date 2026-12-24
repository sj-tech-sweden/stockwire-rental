import EcConfirmDialog from '@sj-tech-sweden/ui/vue/EcConfirmDialog.vue'

/**
 * Asks before something is done, with the shared dialog from @sj-tech-sweden/ui:
 *   confirm($q, t, { title, message, okLabel, danger: true }).onOk(() => …)
 * Use `danger` when it can't be undone. The other props of EcConfirmDialog pass through.
 */
export function confirm($q, t, options) {
  return $q.dialog({
    component: EcConfirmDialog,
    componentProps: { cancelLabel: t('app.actions.cancel'), ...options },
  })
}
