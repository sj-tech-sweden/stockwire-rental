<template>
  <q-page class="q-pa-md ec-page column items-center justify-center text-center">
    <q-icon name="travel_explore" size="64px" color="primary" class="q-mb-md" />
    <h1 class="ec-page-title q-my-none">{{ t('app.notFound.title') }}</h1>
    <p class="ec-text-muted q-mt-sm q-mb-md">{{ t('app.notFound.text') }}</p>
    <q-btn unelevated color="primary" icon="home" to="/" :label="t('app.notFound.home')" />
  </q-page>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>
