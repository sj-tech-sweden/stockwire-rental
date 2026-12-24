// The texts of the shared fields from @sj-tech-sweden/ui, which holds no translations itself.

export const numberLabels = t => ({
  help: t('common.calculatorHint'),
  invalid: t('common.notANumber'),
  range: ({ min, max }) => t('common.numberBetween', { min: min === -Infinity ? '−∞' : min, max: max === Infinity ? '∞' : max }),
})

export const passwordLabels = t => ({ show: t('common.showPassword'), hide: t('common.hidePassword') })

export const copyLabels = t => ({ copy: t('app.actions.copy'), copied: t('common.copied'), failed: t('common.copyFailed') })
