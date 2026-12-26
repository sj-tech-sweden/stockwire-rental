<template>
  <q-btn
    v-if="visible"
    v-bind="$attrs"
    :icon="icon"
    :label="label || undefined"
    :round="!label"
    data-test="move-to-site"
    @click.stop="start"
  >
    <q-tooltip>{{ t('transfers.moveToSite') }}</q-tooltip>
  </q-btn>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'
import { useSitesStore } from '../stores/sites'

// Start a transfer for a product or a device: opens the new-transfer dialog with it filled in.
// Only shown to editors once there is a second site to move to.
defineOptions({ inheritAttrs: false })
const props = defineProps({
  productId: { type: Number, default: null },
  deviceId: { type: Number, default: null },
  label: { type: String, default: '' },
  icon: { type: String, default: 'swap_horiz' },
})
const emit = defineEmits(['start'])

const { t } = useI18n()
const router = useRouter()
const authStore = useAuthStore()
const modulesStore = useModulesStore()
const sitesStore = useSitesStore()

const visible = computed(() => authStore.canEdit && modulesStore.isOn('transfers') && sitesStore.multiSite && (props.productId != null || props.deviceId != null))

function start() {
  emit('start')
  router.push({ path: '/transfers', query: props.deviceId != null ? { device: props.deviceId } : { product: props.productId } })
}
</script>
