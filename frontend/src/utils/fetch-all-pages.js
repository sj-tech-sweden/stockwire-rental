import { api } from '../boot/axios'

const PAGE_SIZE = 500

// Every row of a paginated list endpoint. Without `skip` and `limit` such an
// endpoint answers with the first 100 rows only.
export async function fetchAllPages(url, params = {}) {
  // Keyed by id: a row added while the pages load shifts the next page, which
  // then repeats a row.
  const rows = new Map()
  for (let skip = 0; ; skip += PAGE_SIZE) {
    const { data } = await api.get(url, { params: { ...params, skip, limit: PAGE_SIZE } })
    const items = data?.items ?? (Array.isArray(data) ? data : [])
    for (const row of items) rows.set(row.id, row)
    if (!data?.has_more || !items.length) return [...rows.values()]
  }
}
