<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.crewAvailability.title')" :count="total">
    <q-list v-if="members.length" dense separator>
      <q-item v-for="member in members" :key="member.id" clickable class="q-px-none" @click="openMember(member.id)">
        <q-item-section>
          <q-item-label>{{ member.name }}</q-item-label>
          <q-item-label v-if="member.skills?.length" caption>
            <EcStatusChip v-for="skill in member.skills.slice(0, 2)" :key="skill.id || skill" :label="skill.name || skill" class="q-mr-xs" />
            <span v-if="member.skills.length > 2" class="ec-text-muted">+{{ member.skills.length - 2 }}</span>
          </q-item-label>
        </q-item-section>
      </q-item>
    </q-list>
    <EcEmptyState v-else @click="openCrew" :text="t('home.noActiveCrew')" dense class="cursor-pointer" />
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import WarehouseWidgetCard from './WarehouseWidgetCard.vue'

defineProps({
  members: { type: Array, default: () => [] },
  total: { type: Number, default: 0 },
})

const { t } = useI18n()
const router = useRouter()

async function openMember(id) {
  await router.push(`/crew/${id}`)
}

async function openCrew() {
  await router.push({ path: '/crew' })
}
</script>
