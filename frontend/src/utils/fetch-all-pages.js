import { api } from '../boot/axios'

const PAGE_SIZE = 500
// For all lists together. More would hold up scans and saves: a browser opens about six
// connections to the server.
const PARALLEL_PAGES = 3
const MAX_TRIES = 3

let reading = 0
const waiting = []

async function withSlot(read) {
  if (reading >= PARALLEL_PAGES) await new Promise(resolve => waiting.push(resolve))
  else reading += 1
  try {
    return await read()
  } finally {
    // Hand the slot to the next in line, or give it back.
    const next = waiting.shift()
    if (next) next()
    else reading -= 1
  }
}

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
  const read = async (index) => {
    const { data } = await withSlot(() => api.get(url, { params: { ...params, skip: index * PAGE_SIZE, limit: PAGE_SIZE } }))
    return { items: data?.items ?? (Array.isArray(data) ? data : []), total: data?.total, hasMore: Boolean(data?.has_more) }
  }

  const first = await read(0)
  if (!first.hasMore || !first.items.length) return { rows: uniqueRows([first]), settled: true }

  // The first page says how many rows there are, so the others can load side by side.
  const pageCount = Math.max(Math.ceil((first.total || 0) / PAGE_SIZE), 2)
  const others = Array.from({ length: pageCount - 1 }, (_, i) => read(i + 1))
  const pages = [first, ...await Promise.all(others)]
  // Rows added meanwhile can need more pages than that.
  while (pages.at(-1).hasMore && pages.at(-1).items.length) pages.push(await read(pages.length))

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
