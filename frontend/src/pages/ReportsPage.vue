<template>
  <q-page class="q-pa-md ec-page">
    <EcPageHeader :title="t('reports.title')" />

    <q-tabs v-model="tab" inline-label align="left" class="q-mb-md">
      <q-tab name="warehouse" icon="insights" :label="t('warehouseReports.title')" />
      <q-tab name="letterheads" icon="description" :label="t('reports.letterheads')" />
      <q-tab name="templates" icon="summarize" :label="t('reports.templates')" />
    </q-tabs>

    <q-tab-panels v-model="tab" animated>
      <q-tab-panel name="warehouse" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <WarehouseReports />
        </q-card>
      </q-tab-panel>
      <q-tab-panel name="letterheads" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <LetterheadManager />
        </q-card>
      </q-tab-panel>
      <q-tab-panel name="templates" class="q-pa-none">
        <q-card class="ec-card q-pa-md">
          <ReportTemplateManager />
        </q-card>
      </q-tab-panel>
    </q-tab-panels>
  </q-page>
</template>

<script setup>
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import WarehouseReports from '../components/WarehouseReports.vue'
import LetterheadManager from '../components/LetterheadManager.vue'
import ReportTemplateManager from '../components/ReportTemplateManager.vue'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'

const { t } = useI18n()
const route = useRoute()
const TABS = ['warehouse', 'letterheads', 'templates']
const tab = ref(TABS.includes(route.query.tab) ? route.query.tab : 'warehouse')
</script>
