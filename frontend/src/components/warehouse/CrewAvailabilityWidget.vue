<template>
  <WarehouseWidgetCard :title="t('warehouse.widgets.crewAvailability.title')" :count="total">
    <q-list v-if="members.length" dense separator>
      <q-item v-for="member in members" :key="member.id" clickable class="q-px-none" @click="openMember(member.id)">
        <q-item-section>
          <q-item-label>{{ member.name }}</q-item-label>
          <q-item-label v-if="member.skills?.length" caption>
            <q-badge v-for="skill in member.skills.slice(0, 2)" :key="skill.id || skill" color="teal" class="q-mr-xs" :label="skill.name || skill" />
            <span v-if="member.skills.length > 2" class="ec-text-muted">+{{ member.skills.length - 2 }}</span>
          </q-item-label>
        </q-item-section>
      </q-item>
    </q-list>
    <div v-else class="ec-empty-state q-pa-md cursor-pointer" @click="openCrew">
      <div class="ec-empty-state__text">{{ t('home.noActiveCrew') }}</div>
    </div>
  </WarehouseWidgetCard>
</template>

<script setup>
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'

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
