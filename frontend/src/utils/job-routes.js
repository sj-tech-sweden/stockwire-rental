// The routes a job can be added to: not finished, and without the job. Closest to its first day first.
export function routesForJob(routes, job) {
  const first = Date.parse(job?.start_date || '') || 0
  const distance = route => Math.abs((Date.parse(route.start_date || '') || 0) - first)
  return (routes || [])
    .filter(route => !['completed', 'cancelled'].includes(route.status))
    .filter(route => !(route.stops || []).some(stop => stop.job_id === job?.id))
    .sort((a, b) => distance(a) - distance(b) || a.id - b.id)
}
