import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useAuthStore } from '../stores/auth'
import { useInventoryStore } from '../stores/inventory'
import { useProductModelsStore } from '../stores/productModels'
import { BASE_MODELS, PLAIN_BOX, modelColor } from '@sj-tech-sweden/3d-models'
import { modelName } from '@sj-tech-sweden/3d-models/names'
import { assignedModel, modelToDraw } from '../utils/product-models'
import { confirm } from '../utils/confirm'

const PROBLEMS = new Set(['invalid', 'large', 'external', 'extension', 'picture', 'picture_large', 'triangles', 'empty', 'skeleton'])
export const INHERIT = '' // nothing chosen here
const UPLOADED = ':file' // not a name a base model can have

/**
 * Choosing which 3D model a product, a category or a product type is drawn with. `props` has
 * `scope`, `refId` and, for a product, `product`. Every choice is saved on its own.
 */
export function useModelChoice(props) {
  const { t, locale } = useI18n()
  const $q = useQuasar()
  const store = useProductModelsStore()
  const inventoryStore = useInventoryStore()
  const auth = useAuthStore()
  // Managers edit products; categories and types are the administrators', as on the server.
  const canEdit = computed(() => (props.scope === 'product' ? auth.canEdit : auth.isAdmin))

  const busy = ref(false)
  const own = computed(() => store.find(props.scope, props.refId))
  const categoriesById = computed(() => new Map((inventoryStore.categories || []).map(category => [category.id, category])))

  // The thing being edited as a product, so the same rules decide what is drawn: a category shows
  // what a product in it gets, a type what a product of that type gets.
  const subject = computed(() => {
    if (props.scope === 'product') return { ...props.product, id: props.refId }
    if (props.scope === 'category') return { id: null, category_id: Number(props.refId), product_type: 'equipment' }
    return { id: null, category_id: null, product_type: props.refId }
  })
  const draw = computed(() => modelToDraw(subject.value, store.index, categoriesById.value))

  const nameOf = key => modelName(key, locale.value)
  // What it is drawn with when nothing is chosen here.
  const inherited = computed(() => {
    const category = props.scope === 'category' ? categoriesById.value.get(Number(props.refId)) : null
    const from = props.scope === 'product_type'
      ? null
      : assignedModel(category ? { ...subject.value, category_id: category.parent_id } : subject.value, store.index, categoriesById.value, { above: true })
    if (from) return from.source === 'file' ? from.file_name || t('inventory.models.uploaded') : nameOf(from.base_model)
    return nameOf(subject.value.product_type === 'case' ? 'flight_case' : PLAIN_BOX)
  })
  const choice = computed(() => (own.value ? (own.value.source === 'file' ? UPLOADED : own.value.base_model) : INHERIT))
  const options = computed(() => [
    { value: INHERIT, label: t('inventory.models.inherit', { model: inherited.value }) },
    ...(own.value?.source === 'file' ? [{ value: UPLOADED, label: t('inventory.models.uploaded') }] : []),
    ...BASE_MODELS.map(key => ({ value: key, label: nameOf(key) })),
  ])

  function explain(error) {
    const detail = error?.response?.data?.detail
    if (PROBLEMS.has(detail?.code)) return t(`inventory.models.problem_${detail.code}`)
    return typeof detail === 'string' ? detail : t('inventory.models.failed')
  }
  async function run(action) {
    if (busy.value) return
    busy.value = true
    try {
      await action()
    } catch (error) {
      $q.notify({ type: 'negative', message: explain(error) })
    } finally {
      busy.value = false
    }
  }

  function choose(value) {
    if (value === choice.value) return
    const change = () => run(() => (value === INHERIT
      ? store.removeModel(props.scope, props.refId)
      : store.setModel(props.scope, props.refId, { base_model: value, fit: 'contain', turn: 0, color: null })))
    if (own.value?.source !== 'file') { change(); return }
    // The uploaded file is deleted with this, so ask.
    confirm($q, t, {
      title: t('inventory.models.replaceTitle'),
      message: t('inventory.models.replaceText', { name: own.value.file_name }),
      okLabel: t('app.actions.delete'),
      danger: true,
    }).onOk(change)
  }
  function adjust(patch) {
    const { base_model: base, fit, turn, color = null } = own.value
    run(() => store.setModel(props.scope, props.refId, { base_model: base || null, fit, turn, color, ...patch }))
  }

  // The colour of the cloth or lacquer. Null for a model without any, such as a speaker or an uploaded file.
  const usualColor = computed(() => (draw.value?.base && !draw.value.fileId ? modelColor(draw.value.base) : null))
  const color = computed(() => draw.value?.paint || usualColor.value)
  function paint(value) {
    const chosen = value && value !== usualColor.value ? value : null
    if (chosen === (draw.value?.paint || null)) return
    // With nothing chosen here, the model that applies is chosen here together with its colour.
    if (own.value) adjust({ color: chosen })
    else run(() => store.setModel(props.scope, props.refId, { base_model: draw.value.base, fit: 'contain', turn: draw.value.turn || 0, color: chosen || usualColor.value }))
  }

  return { store, canEdit, busy, own, draw, choice, options, run, choose, adjust, usualColor, color, paint }
}
