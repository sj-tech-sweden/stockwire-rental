<template>
  <EcDialog
    :model-value="modelValue"
    persistent
    @update:model-value="$emit('update:modelValue', $event)"
    :title="category ? t('inventory.editCategory') : t('inventory.newCategory')"
  >
    <q-form ref="formRef" @submit.prevent="save">
      <q-input
        v-model="form.name" :label="t('users.name')" outlined dense autofocus maxlength="120" class="q-mb-sm" data-test="category-name"
        :rules="[v => !!v?.trim() || t('login.required')]"
      />
      <q-input
        v-for="(_, other) in form.others" :key="other" v-model="form.others[other]" outlined dense maxlength="120" class="q-mb-md"
        :label="t('inventory.categoryTools.nameIn', { language: languageName(other) })" :data-test="`category-name-${other}`"
        :hint="emptyHint(other)"
      />
      <SearchSelect v-model="form.parent_id" :options="parentCategoryOptions" :label="t('inventory.parentCategory')" class="q-mb-sm" />
      <q-toggle v-model="form.is_active" :label="t('settings.auth.active')" color="primary" />
      <div class="text-caption ec-text-muted q-mb-sm">{{ t('inventory.categoryTools.activeHint') }}</div>
      <q-expansion-item v-if="category?.id > 0" v-model="modelExpanded" icon="view_in_ar" :label="t('inventory.models.title')" dense header-class="rounded-borders" data-test="category-model">
        <div class="q-pa-sm">
          <ProductModelField v-if="modelExpanded" scope="category" :ref-id="category.id" />
        </div>
      </q-expansion-item>
      <EcBanner v-if="error" tone="danger" :text="error" class="q-mt-sm" />
    </q-form>
    <template #actions>
      <q-btn flat :label="t('app.actions.cancel')" @click="$emit('update:modelValue', false)" />
      <q-btn color="primary" unelevated :label="category ? t('app.actions.save') : t('app.actions.create')" :loading="saving" @click="save" />
    </template>
  </EcDialog>
</template>

<script setup>
import ProductModelField from './ProductModelField.vue'
import SearchSelect from './SearchSelect.vue'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import EcDialog from '@sj-tech-sweden/ui/vue/EcDialog.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import { useInventoryStore } from '../stores/inventory'
import { categoryNameForm, categoryOptions, emptyNameIn, nextSortOrder, planCategoryNames, withDescendants } from '../utils/categories'

const props = defineProps({
  modelValue: { type: Boolean, required: true },
  category: { type: Object, default: null },
  // Where a new category goes
  parentId: { type: Number, default: null },
})

const emit = defineEmits(['update:modelValue', 'saved'])

const { t, te, locale } = useI18n()
const $q = useQuasar()
const store = useInventoryStore()

const formRef = ref(null)
const saving = ref(false)
const modelExpanded = ref(false) // the preview loads the 3D code, so only once asked for
const error = ref('')

const makeForm = () => ({
  ...categoryNameForm(props.category, locale.value),
  parent_id: (props.category ? props.category.parent_id : props.parentId) ?? null,
  is_active: props.category?.is_active ?? true,
})
const form = ref(makeForm())

watch(() => props.modelValue, (open) => {
  if (!open) return
  error.value = ''
  modelExpanded.value = false
  form.value = makeForm()
})

const languageName = code => (te(`app.language.${code}`) ? t(`app.language.${code}`) : code)

function emptyHint(other) {
  const name = form.value.name?.trim()
  if (!name || form.value.others[other]?.trim()) return undefined
  return t('inventory.categoryTools.emptyName', { name: emptyNameIn(props.category, name, locale.value, other) })
}

// A category can't go into itself or into something below it.
const parentCategoryOptions = computed(() => [
  { label: t('inventory.root'), value: null },
  ...categoryOptions(store.categoryTree, t, {
    without: props.category ? withDescendants(store.categories, props.category.id) : undefined,
  }),
])

async function save() {
  const valid = await formRef.value?.validate()
  if (!valid || saving.value) return

  saving.value = true
  error.value = ''
  try {
    const names = planCategoryNames(props.category, { ...form.value, name: form.value.name.trim() }, locale.value)
    const payload = { name: names.name, parent_id: form.value.parent_id, is_active: !!form.value.is_active }
    // Editing keeps its place; a new or moved one goes last.
    payload.sort_order = props.category && (props.category.parent_id ?? null) === payload.parent_id
      ? Number(props.category.sort_order ?? 0)
      : nextSortOrder(store.categories, payload.parent_id)

    const { id } = props.category
      ? await store.updateCategory(props.category.id, payload)
      : await store.createCategory(payload)
    try {
      await store.saveCategoryTranslations(id, names.translations)
      $q.notify({ type: 'positive', message: props.category ? t('inventory.categoryUpdated') : t('inventory.categoryCreated') })
    } catch {
      // The category itself is saved, so don't let a second try create it again.
      $q.notify({ type: 'warning', message: t('inventory.categoryTools.namesFailed') })
    }

    emit('saved', id)
    emit('update:modelValue', false)
  } catch (err) {
    error.value = err?.response?.data?.detail || t('inventory.failedSaveCategory')
  } finally {
    saving.value = false
  }
}
</script>
