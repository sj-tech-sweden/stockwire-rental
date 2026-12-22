import { api } from '../boot/axios'

const PAGE_SIZE = 500
// More would hold up the page's other requests: a browser opens about six at a time.
const PARALLEL_PAGES = 3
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
  const read = async (skip) => {
    const { data } = await api.get(url, { params: { ...params, skip, limit: PAGE_SIZE } })
    return { items: data?.items ?? (Array.isArray(data) ? data : []), total: data?.total, hasMore: Boolean(data?.has_more) }
  }

  const first = await read(0)
  if (!first.hasMore || !first.items.length) return { rows: uniqueRows([first]), settled: true }

  // The first page says how many rows there are, so the others can load side by side.
  const pageCount = Math.max(Math.ceil((first.total || 0) / PAGE_SIZE), 2)
  const pages = [first]
  let next = 1
  const worker = async () => {
    while (next < pageCount) {
      const index = next
      next += 1
      pages[index] = await read(index * PAGE_SIZE)
    }
  }
  await Promise.all(Array.from({ length: PARALLEL_PAGES }, worker))

  const rows = uniqueRows(pages)
  // The count can match by chance, with a deleted row in and another one missed,
  // so the total must also be the same on every page.
  const settled = pages.every(page => page.total === rows.length)
  return { rows, settled }
}

// Keyed by id, because a shifted page can also repeat a row.
function uniqueRows(pages) {
  const rows = new Map()
  for (const { items } of pages) {
    for (const row of items) rows.set(row.id, row)
  }
  return [...rows.values()]
}
