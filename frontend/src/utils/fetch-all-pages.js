import { api } from '../boot/axios'

const PAGE_SIZE = 500
const MAX_TRIES = 3

// Every row of a paginated list endpoint. Without `skip` and `limit` such an
// endpoint answers with the first 100 rows only.
export async function fetchAllPages(url, params = {}) {
  for (let attempt = 1; ; attempt += 1) {
    const { rows, settled } = await readPages(url, params)
    // A row added or deleted while the pages load shifts the later pages, so one
    // can be missed. Start again then, but not forever on a very busy list.
    if (settled || attempt === MAX_TRIES) return rows
  }
}

async function readPages(url, params) {
  // Keyed by id, because a shifted page can also repeat a row.
  const rows = new Map()
  const totals = new Set()
  for (let skip = 0; ; skip += PAGE_SIZE) {
    const { data } = await api.get(url, { params: { ...params, skip, limit: PAGE_SIZE } })
    const items = data?.items ?? (Array.isArray(data) ? data : [])
    for (const row of items) rows.set(row.id, row)
    totals.add(data?.total)
    if (!data?.has_more || !items.length) {
      // The count can match by chance, with a deleted row in and another one
      // missed, so the total must also be the same on every page.
      const settled = !skip || (totals.size === 1 && totals.has(rows.size))
      return { rows: [...rows.values()], settled }
    }
  }
}
