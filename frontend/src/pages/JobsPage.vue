<template>
  <q-page class="q-pa-md ec-page">
    <EcPageHeader :title="t('jobs.title')">
      <q-btn-toggle
        v-model="viewMode"
        flat
        dense
        toggle-color="primary"
        :options="[
          { label: t('jobs.viewTable'), value: 'table', icon: 'table_rows' },
          { label: t('jobs.viewCalendar'), value: 'calendar', icon: 'view_agenda' },
        ]"
      />
      <q-btn v-if="jobsFeedUrl" flat dense icon="calendar_month" :label="t('jobs.calendarFeed')" :title="t('jobs.calendarFeedTitle')" @click="copyFeedUrl(jobsFeedUrl)" />
      <q-btn v-if="authStore.canEdit" color="primary" icon="add" :label="t('jobs.newJob')" data-tour="jobs-new" unelevated @click="openCreate" />
    </EcPageHeader>

    <EcBanner v-if="showCachedOfflineBanner" tone="warning" :text="t('jobs.cachedOfflineBanner')" class="q-mb-md" />

    <q-input v-model="search" dense outlined clearable class="jobs-search q-mb-sm" :placeholder="t('jobs.searchJobs')">
      <template #prepend>
        <q-icon name="search" />
      </template>
    </q-input>

    <EcFilters :label="t('app.general.filters')" :active="activeFilterCount">
      <div class="row q-col-gutter-sm items-end">
        <div class="col-12 col-sm-6 col-md-3">
          <q-select
            v-model="selectedStatuses"
            :options="statusOptions"
            emit-value
            map-options
            outlined
            dense
            use-chips
            multiple
            :label="t('jobs.filterByStatus')"
            clearable
          />
        </div>
        <div class="col-12 col-sm-6 col-md-3">
          <q-select
            v-model="filterCompanyId"
            :options="companyFilterOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('jobs.filterByCompany')"
          />
        </div>
        <div class="col-12 col-sm-6 col-md-3">
          <q-select
            v-model="filterVenueId"
            :options="venueOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('jobs.filterByVenue')"
          />
        </div>
        <div v-if="modulesStore.isOn('projects')" class="col-12 col-sm-6 col-md-3">
          <q-select
            v-model="filterProjectIdLocal"
            :options="projectOptions"
            emit-value
            map-options
            outlined
            dense
            clearable
            :label="t('jobs.filterByProject')"
          />
        </div>
        <div class="col-6 col-sm-3">
          <DateField v-model="filterStartDateFrom" clearable :label="t('jobs.startDateFrom')" />
        </div>
        <div class="col-6 col-sm-3">
          <DateField v-model="filterStartDateTo" clearable :label="t('jobs.startDateTo')" />
        </div>
        <div v-if="hasActiveFilters" class="col-auto">
          <q-btn flat dense color="negative" icon="filter_alt_off" :label="t('jobs.clearFilters')" @click="clearAllFilters" />
        </div>
      </div>
    </EcFilters>

    <div class="row q-col-gutter-sm q-mb-md">
      <div class="col-6 col-sm-4 col-md-2">
        <q-card class="ec-card q-pa-sm">
          <div class="ec-metric-label">{{ t('jobs.totalJobs') }}</div>
          <div class="ec-metric-value">{{ jobsStore.jobs.length }}</div>
        </q-card>
      </div>
      <div v-for="status in JOB_STATUSES" :key="status.value" class="col-6 col-sm-4 col-md-2">
        <q-card class="ec-card q-pa-sm">
          <div class="ec-metric-label">{{ statusLabel(status.value) }}</div>
          <div class="ec-metric-value">{{ jobStatusCounts[status.value] || 0 }}</div>
        </q-card>
      </div>
    </div>

    <DataTable
      name="jobs"
      v-if="viewMode === 'table'"
      :rows="visibleJobs"
      :columns="columns"
      row-key="id"
      data-tour="jobs-list"
      :grid="compactGrid"
      :hide-header="compactGrid"
      flat
      bordered
      :loading="pageLoading || jobsStore.loading"
      :pagination="{ rowsPerPage: 50, sortBy: 'start_date', descending: false }"
      :rows-per-page-options="[25, 50, 100, 0]"
      :no-data-label="noDataLabel"
      class="ec-card"
      @row-dblclick="(evt, row) => router.push(`/jobs/${row.id}`)"
    >
      <template #body-cell-status="props">
        <q-td :props="props">
          <EcStatusChip :label="statusLabel(props.value)" :tone="statusTone(props.value)" />
        </q-td>
      </template>

      <template #body-cell-productionplanner="props">
        <q-td :props="props">
          <div class="row items-center q-gutter-xs">
            <q-btn
              v-if="productionplannerEnabled && props.row.productionplanner_project_id"
              flat
              dense
              round
              icon="open_in_new"
              color="positive"
              :aria-label="t('jobs.openInProductionPlanner')"
              @click="openProductionPlanner(props.row.productionplanner_project_id)"
            >
              <q-tooltip>{{ t('jobs.openInProductionPlanner') }}</q-tooltip>
            </q-btn>
            <q-icon v-else name="link_off" color="grey" />
          </div>
        </q-td>
      </template>

      <template #body-cell-sales_price="props">
        <q-td :props="props">
          {{ formatMoney(props.value) }}
        </q-td>
      </template>

      <template #body-cell-venue_name="props">
        <q-td :props="props">
          <div class="row items-center q-gutter-xs no-wrap">
            <span>{{ props.value || t('jobs.unassigned') }}</span>
            <q-btn
              v-if="jobVenueMapLink(props.row)"
              flat
              dense
              round
              icon="open_in_new"
              color="primary"
              size="sm"
              :href="jobVenueMapLink(props.row)"
              target="_blank"
              rel="noopener noreferrer"
              :aria-label="t('jobs.openVenueMap')"
            />
          </div>
        </q-td>
      </template>

      <template #body-cell-invoice_paid="props">
        <q-td :props="props">
          <EcStatusChip :label="props.value ? t('jobs.paid') : t('jobs.unpaid')" :tone="props.value ? 'success' : 'warning'" />
        </q-td>
      </template>

      <template #body-cell-actions="props">
        <q-td :props="props" auto-width>
          <q-btn flat round dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" class="q-mr-xs" :to="`/jobs/${props.row.id}`" />
          <template v-if="authStore.canEdit">
            <q-btn v-if="productionplannerEnabled" flat round dense icon="sync" color="info" class="q-mr-xs" @click="syncToProductionPlanner(props.row)" :label="t('jobs.syncToPP')" :disable="jobsStore.loading" />
            <q-btn v-if="productionplannerEnabled && props.row.productionplanner_project_id" flat round dense icon="open_in_new" color="primary" class="q-mr-xs" @click="openProductionPlanner(props.row.productionplanner_project_id)" :label="t('jobs.openInPP')" />
            <q-btn flat round dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" data-tour="job-delete" @click="confirmDelete(props.row)" />
          </template>
        </q-td>
      </template>

      <template #item="props">
        <div class="q-pa-xs col-12">
          <q-card flat bordered>
            <q-card-section class="q-pb-sm">
              <div class="row items-center justify-between">
                <div class="text-subtitle2">{{ props.row.job_code }}</div>
                <EcStatusChip :label="statusLabel(props.row.status)" :tone="statusTone(props.row.status)" />
              </div>
              <div class="text-caption ec-text-muted">{{ props.row.description || t('jobs.noDescription') }}</div>
            </q-card-section>
            <q-card-section class="q-pt-none q-pb-sm">
              <div class="text-caption" v-if="props.row.company_name">{{ t('jobs.company') }}: {{ props.row.company_name }}</div>
              <div class="text-caption" v-if="props.row.contact_person_name">{{ t('jobs.contactPerson') }}: {{ props.row.contact_person_name }}</div>
              <div class="text-caption" v-if="!props.row.company_name && !props.row.contact_person_name">{{ t('jobs.customerLabel') }}: {{ companyNameForId(props.row.company_id) || t('jobs.unassigned') }}</div>
              <div class="text-caption">
                {{ t('jobs.venueLabel') }}: {{ venueNameForId(props.row.venue_id) || t('jobs.unassigned') }}
                <a
                  v-if="jobVenueMapLink(props.row)"
                  :href="jobVenueMapLink(props.row)"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-primary q-ml-xs"
                >
                  {{ t('jobs.openVenueMap') }}
                </a>
              </div>
              <div v-if="authStore.canSeeFinances" class="text-caption">{{ t('jobs.salesLabel') }}: {{ formatMoney(props.row.sales_price) }}</div>
              <div v-if="authStore.canSeeFinances" class="text-caption">{{ t('jobs.invoiceLabel') }}: {{ props.row.invoice_paid ? t('jobs.paid') : t('jobs.unpaid') }}</div>
              <div class="text-caption">{{ props.row.start_date || '-' }} {{ t('jobs.to') }} {{ props.row.end_date || '-' }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense icon="edit" :aria-label="t('app.actions.edit')" color="primary" :to="`/jobs/${props.row.id}`" />
              <template v-if="authStore.canEdit">
              <q-btn v-if="productionplannerEnabled" flat dense round icon="sync" color="info" :aria-label="t('jobs.syncToPP')" :disable="jobsStore.loading" @click="syncToProductionPlanner(props.row)">
                <q-tooltip>{{ t('jobs.syncToPP') }}</q-tooltip>
              </q-btn>
              <q-btn v-if="productionplannerEnabled && props.row.productionplanner_project_id" flat dense round icon="open_in_new" color="primary" :aria-label="t('jobs.openInProductionPlanner')" @click="openProductionPlanner(props.row.productionplanner_project_id)">
                <q-tooltip>{{ t('jobs.openInProductionPlanner') }}</q-tooltip>
              </q-btn>
              <q-btn flat dense icon="delete" :aria-label="t('app.actions.delete')" color="negative" data-tour="job-delete" @click="confirmDelete(props.row)" />
              </template>
            </q-card-actions>
          </q-card>
        </div>
      </template>
    </DataTable>

    <!-- Calendar view -->
    <div v-else class="row q-col-gutter-sm">
      <div class="col-12 col-md-6">
        <q-card class="ec-card q-pa-md">
          <q-date
            v-model="calendarDate"
            :events="calendarEvents"
            event-color="primary"
            today-btn
            class="full-width"
            :locale="calendarLocale"
            first-day-of-week="1"
          />
        </q-card>
      </div>
      <div class="col-12 col-md-6">
        <q-card class="ec-card q-pa-md full-height">
          <div class="text-subtitle1 q-mb-sm">{{ t('jobs.jobsOnDate', { date: formatDate(calendarDate.replace(/\//g, '-')) }) }}</div>
          <q-list v-if="jobsForCalendarDate.length" dense separator>
            <q-item v-for="job in jobsForCalendarDate" :key="job.id" clickable :to="`/jobs/${job.id}`">
              <q-item-section>
                <q-item-label>{{ job.job_code }}</q-item-label>
                <q-item-label caption>
                  <EcStatusChip :label="statusLabel(job.status)" :tone="statusTone(job.status)" class="q-mr-xs" />
                  {{ job.company_name || companyNameForId(job.company_id) || t('jobs.unassigned') }}
                </q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-item-label caption>{{ job.start_date || '-' }} {{ t('jobs.to') }} {{ job.end_date || '-' }}</q-item-label>
              </q-item-section>
            </q-item>
          </q-list>
          <EcEmptyState v-else :text="t('jobs.noJobsOnDate')" dense />
        </q-card>
      </div>
    </div>

    <JobDeleteDialog
      v-model="deleteDialogOpen"
      :job="deleteTarget"
      @deleted="onJobDeleted"
    />
  </q-page>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { displayLocale } from '../utils/display-locale'
import { copyToClipboard, useQuasar } from 'quasar'
import EcFilters from '@sj-tech-sweden/ui/vue/EcFilters.vue'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import EcBanner from '@sj-tech-sweden/ui/vue/EcBanner.vue'
import EcEmptyState from '@sj-tech-sweden/ui/vue/EcEmptyState.vue'
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue'

import { JOB_STATUSES, useJobsStore } from '../stores/jobs'
import { useCompaniesStore } from '../stores/companies'
import { usePersonsStore } from '../stores/persons'
import { useVenuesStore } from '../stores/venues'
import { useInventoryStore } from '../stores/inventory'
import { useAuthStore } from '../stores/auth'
import { useModulesStore } from '../stores/modules'
import { useSettingsStore } from '../stores/settings'
import { useProjectsStore } from '../stores/projects'
import { useCompactGrid } from '../composables/useCompactGrid'
import { normalizeCurrencyCode } from '../constants/currencies'
import { googleMapsSearchUrl, locationQueryFromParts } from '../utils/maps'
import { getApiBaseUrl } from '../utils/runtime-config'
import JobDeleteDialog from '../components/JobDeleteDialog.vue'
import DateField from '../components/DateField.vue'
import { columnsFor } from '../utils/finance-access'
import DataTable from '../components/DataTable.vue'

const compactGrid = useCompactGrid(1024)
const jobsStore = useJobsStore()
const companiesStore = useCompaniesStore()
const personsStore = usePersonsStore()
const venuesStore = useVenuesStore()
const inventoryStore = useInventoryStore()
const authStore = useAuthStore()
const modulesStore = useModulesStore()
const settingsStore = useSettingsStore()
const projectsStore = useProjectsStore()
const route = useRoute()
const router = useRouter()
const { t, locale } = useI18n()
const $q = useQuasar()

const pageLoading = ref(false)
const viewMode = ref('table')
const calendarDate = ref(new Date().toISOString().slice(0, 10).replace(/-/g, '/'))
const search = ref('')
const selectedStatuses = ref([])
const filterCompanyId = ref(null)
const filterVenueId = ref(null)
const filterProjectIdLocal = ref(null)
const filterStartDateFrom = ref('')
const filterStartDateTo = ref('')
const showCachedOfflineBanner = computed(() => (
  jobsStore.fetchSource === 'snapshot' || inventoryStore.fetchSource === 'snapshot'
))

const deleteDialogOpen = ref(false)
const deleteTarget = ref(null)

const jobsFeedUrl = computed(() => {
  const feeds = settingsStore.calendarFeeds || []
  const jobsFeed = feeds.find(f => f.feed_type === 'jobs' && f.is_active)
  if (!jobsFeed) return ''
  return `${getApiBaseUrl()}/api/v1/calendar/${jobsFeed.token}/feed.ics`
})

function copyFeedUrl(text) {
  copyToClipboard(text).then(() => {
    $q.notify({ type: 'positive', message: t('jobs.calendarFeedCopied') })
  }).catch(() => {
    $q.notify({ type: 'negative', message: t('jobs.calendarFeedCopyFailed') })
  })
}

const productionplannerEnabled = computed(() => settingsStore.integrations?.productionplanner?.enabled === true)

const statusFilters = computed(() => JOB_STATUSES.map(status => ({
  ...status,
  label: statusLabel(status.value),
})))

function statusTone(value) {
  return JOB_STATUSES.find(status => status.value === value)?.tone ?? 'neutral'
}

function statusLabel(value) {
  const normalized = String(value || '').toLowerCase()
  const mapping = {
    draft: t('jobs.statusDraft'),
    confirmed: t('jobs.statusConfirmed'),
    in_progress: t('jobs.statusInProgress'),
    completed: t('jobs.statusCompleted'),
    cancelled: t('jobs.statusCancelled'),
  }
  return mapping[normalized] || value
}

const statusOptions = computed(() =>
  statusFilters.value.map(s => ({ label: s.label, value: s.value }))
)

const companyFilterOptions = computed(() =>
  companiesStore.companies
    .map(c => ({ label: c.name, value: c.id }))
    .sort((a, b) => a.label.localeCompare(b.label))
)

const venueOptions = computed(() =>
  venuesStore.venues
    .map(v => ({ label: v.name, value: v.id }))
    .sort((a, b) => a.label.localeCompare(b.label))
)

const projectOptions = computed(() =>
  projectsStore.projects
    .map(p => ({ label: p.name, value: p.id }))
    .sort((a, b) => a.label.localeCompare(b.label))
)

function normalizeDate(value) {
  if (!value) return null
  if (typeof value === 'string') {
    const match = value.match(/^(\d{4}-\d{2}-\d{2})/)
    return match ? match[1] : null
  }
  if (value instanceof Date && !Number.isNaN(value.getTime())) {
    const year = value.getFullYear()
    const month = String(value.getMonth() + 1).padStart(2, '0')
    const day = String(value.getDate()).padStart(2, '0')
    return `${year}-${month}-${day}`
  }
  return null
}

function formatDate(value) {
  const normalized = normalizeDate(value)
  if (!normalized) return '—'
  const [year, month, day] = normalized.split('-').map(Number)
  return new Date(year, month - 1, day).toLocaleDateString(displayLocale())
}

function formatMoney(value) {
  const amount = Number(value || 0)
  const currentCurrency = normalizeCurrencyCode(settingsStore.companyProfile?.currency, 'SEK')
  try {
    return new Intl.NumberFormat('sv-SE', {
      style: 'currency',
      currency: currentCurrency,
      maximumFractionDigits: 2,
    }).format(amount)
  } catch {
    return new Intl.NumberFormat('sv-SE', {
      style: 'currency',
      currency: 'SEK',
      maximumFractionDigits: 2,
    }).format(amount)
  }
}

const showProductionPlannerColumn = computed(() =>
  productionplannerEnabled.value && visibleJobs.value.some(job => job.productionplanner_project_id)
)

const columns = computed(() => columnsFor([
  { name: 'job_code', label: t('jobs.jobCode'), field: 'job_code', sortable: true, align: 'left' },
  { name: 'description', label: t('jobs.description'), field: 'description', sortable: true, align: 'left' },
  { name: 'company_name', label: t('jobs.company'), field: 'company_name', sortable: true, align: 'left' },
  { name: 'contact_person_name', label: t('jobs.contactPerson'), field: 'contact_person_name', sortable: true, align: 'left' },
  { name: 'venue_name', label: t('jobs.venue'), field: 'venue_name', min: 170, sortable: true, align: 'left' },
  ...(modulesStore.isOn('projects')
    ? [{ name: 'project_name', label: t('jobs.project'), field: 'project_name', sortable: true, align: 'left' }]
    : []),
  { name: 'status', label: t('jobs.status'), field: 'status', sortable: true, align: 'left' },
  ...(showProductionPlannerColumn.value
    ? [{ name: 'productionplanner', label: t('jobs.productionPlanner'), field: 'productionplanner_project_id', sortable: false, align: 'left' }]
    : []),
  { name: 'sales_price', label: t('jobs.salesLabel'), field: 'sales_price', sortable: true, align: 'right' },
  { name: 'invoice_paid', label: t('jobs.invoiceLabel'), field: 'invoice_paid', sortable: true, align: 'left' },
  { name: 'start_date', label: t('jobs.start'), field: 'start_date', sortable: true, align: 'left', format: formatDate },
  { name: 'end_date', label: t('jobs.end'), field: 'end_date', sortable: true, align: 'left', format: formatDate },
  { name: 'created_at', label: t('jobs.created'), field: 'created_at', sortable: true, align: 'left', format: formatDate },
  { name: 'actions', buttons: 4, label: '', field: 'actions', align: 'right' },
], authStore.canSeeFinances))

const jobsWithProject = computed(() => {
  // Maps, because a search through every list for every job makes the page freeze.
  const projects = new Map(projectsStore.projects.map(p => [p.id, p.name]))
  const companies = new Map(companiesStore.companies.map(c => [c.id, c.name]))
  const persons = new Map(personsStore.persons.map(p => [p.id, `${p.first_name} ${p.last_name}`]))
  return jobsStore.jobs.map(job => ({
    ...job,
    project_name: projects.get(job.project_id) || '',
    company_name: companies.get(job.company_id) || '',
    contact_person_name: persons.get(job.contact_person_id) || '',
  }))
})

const filterProjectId = computed(() => {
  const raw = route.query.projectId
  return raw && modulesStore.isOn('projects') ? Number(raw) : null
})

// Hidden with the Projects module, so it must not filter either.
const projectFilter = computed(() => (modulesStore.isOn('projects') ? filterProjectIdLocal.value : null))

const jobStatusCounts = computed(() => {
  const counts = {}
  for (const job of jobsStore.jobs || []) {
    const value = String(job.status || '').toLowerCase()
    counts[value] = (counts[value] || 0) + 1
  }
  return counts
})

const visibleJobs = computed(() => {
  const term = search.value.trim().toLowerCase()
  return jobsWithProject.value.filter(job => {
    if (filterProjectId.value && job.project_id !== filterProjectId.value) return false
    if (selectedStatuses.value?.length && !selectedStatuses.value.includes(job.status)) return false
    if (filterCompanyId.value && job.company_id !== filterCompanyId.value) return false
    if (filterVenueId.value && job.venue_id !== filterVenueId.value) return false
    if (projectFilter.value && job.project_id !== projectFilter.value) return false
    if (filterStartDateFrom.value && job.start_date < filterStartDateFrom.value) return false
    if (filterStartDateTo.value && job.start_date > filterStartDateTo.value) return false
    if (!term) return true
    return [job.job_code, job.description, job.company_name, job.contact_person_name, job.venue_name, modulesStore.isOn('projects') && job.project_name, job.status]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(term))
  })
})

const hasActiveFilters = computed(() =>
  (selectedStatuses.value?.length || 0) > 0 ||
  filterCompanyId.value !== null ||
  filterVenueId.value !== null ||
  projectFilter.value !== null ||
  filterStartDateFrom.value !== '' ||
  filterStartDateTo.value !== '' ||
  search.value.trim() !== ''
)

// The search stands outside the filters, so it isn't counted here.
const activeFilterCount = computed(() => [
  selectedStatuses.value?.length,
  filterCompanyId.value !== null,
  filterVenueId.value !== null,
  projectFilter.value !== null,
  filterStartDateFrom.value,
  filterStartDateTo.value,
].filter(Boolean).length)

const noDataLabel = computed(() => {
  if (jobsStore.jobs.length === 0) return t('jobs.noJobs')
  if (hasActiveFilters.value) return t('jobs.noJobsMatchFilters')
  return t('jobs.noJobs')
})

const isSwedish = computed(() => String(locale.value || 'en').toLowerCase().startsWith('sv'))

const calendarLocale = computed(() => {
  if (!isSwedish.value) return undefined
  return {
    days: ['Söndag', 'Måndag', 'Tisdag', 'Onsdag', 'Torsdag', 'Fredag', 'Lördag'],
    daysShort: ['Sön', 'Mån', 'Tis', 'Ons', 'Tor', 'Fre', 'Lör'],
    months: ['Januari', 'Februari', 'Mars', 'April', 'Maj', 'Juni', 'Juli', 'Augusti', 'September', 'Oktober', 'November', 'December'],
    monthsShort: ['Jan', 'Feb', 'Mar', 'Apr', 'Maj', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dec'],
  }
})

const calendarEvents = computed(() =>
  visibleJobs.value
    .map(job => normalizeDate(job.start_date))
    .filter(Boolean)
    .map(date => date.replace(/-/g, '/'))
)

const jobsForCalendarDate = computed(() => {
  const selected = normalizeDate(calendarDate.value.replace(/\//g, '-'))
  if (!selected) return []
  return visibleJobs.value.filter(job => normalizeDate(job.start_date) === selected)
})

function clearAllFilters() {
  selectedStatuses.value = []
  filterCompanyId.value = null
  filterVenueId.value = null
  filterProjectIdLocal.value = null
  filterStartDateFrom.value = ''
  filterStartDateTo.value = ''
  search.value = ''
}

watch(selectedStatuses, (val) => {
  if (val === null) selectedStatuses.value = []
})

async function loadData() {
  pageLoading.value = true
  try {
    await Promise.all([
      jobsStore.fetchAll(),
      companiesStore.fetchAll(),
      personsStore.fetchAll(),
      venuesStore.fetchAll(),
      inventoryStore.fetchAll(),
      settingsStore.fetchIntegrations(),
      settingsStore.fetchCompanyProfile(),
      projectsStore.fetchAll(),
      settingsStore.fetchCalendarFeeds(),
    ])
  } finally {
    pageLoading.value = false
  }
}

async function applyRouteContext() {
  const status = String(route.query.status || '').trim().toLowerCase()
  if (status && JOB_STATUSES.some(item => item.value === status)) {
    selectedStatuses.value = [status]
  }

  const focusJobId = Number(route.query.focusJobId || 0)
  if (focusJobId > 0) {
    const target = jobsStore.jobs.find(item => item.id === focusJobId)
    if (target) {
      await router.replace(`/jobs/${target.id}`)
      return
    }
  }

  if (route.query.focusJobId || route.query.status) {
    const nextQuery = { ...route.query }
    delete nextQuery.focusJobId
    delete nextQuery.status
    await router.replace({ path: '/jobs', query: nextQuery })
  }
}

onMounted(async () => {
  await loadData()
  await applyRouteContext()
})

watch(
  () => [route.query.focusJobId, route.query.status],
  async ([focusJobId, status]) => {
    if (!focusJobId && !status) return
    await applyRouteContext()
  }
)

function companyNameForId(id) {
  return companiesStore.companies.find(company => company.id === id)?.name ?? ''
}

function venueNameForId(id) {
  return venuesStore.venues.find(venue => venue.id === id)?.name ?? ''
}

function jobVenueMapLink(job) {
  if (!job) return ''
  const venue = venuesStore.venues.find(item => item.id === job.venue_id)
  return googleMapsSearchUrl(locationQueryFromParts(venue || { name: job.venue_name }))
}

function openCreate() {
  router.push('/jobs/new')
}

function confirmDelete(job) {
  deleteTarget.value = job
  deleteDialogOpen.value = true
}

async function syncToProductionPlanner(job) {
  try {
    const result = await jobsStore.syncJobToProductionPlanner(job.id)
    if (result?.success !== true) {
      console.error('ProductionPlanner sync failed:', result?.message || 'Unknown error')
      $q.notify({ type: 'negative', message: result?.message || t('jobs.syncPPFailed') })
      return
    }
    await jobsStore.fetchAll()
    $q.notify({ type: 'positive', message: t('jobs.syncPPSuccess') })
  } catch (error) {
    console.error('Failed to sync to ProductionPlanner:', error)
    $q.notify({ type: 'negative', message: t('jobs.syncPPFailed') })
  }
}

function openProductionPlanner(productionPlannerProjectId) {
  if (productionPlannerProjectId) {
    window.open(jobsStore.getProductionPlannerUrl(productionPlannerProjectId), '_blank', 'noopener,noreferrer')
  }
}

function onJobDeleted() {
  deleteDialogOpen.value = false
  deleteTarget.value = null
}
</script>
