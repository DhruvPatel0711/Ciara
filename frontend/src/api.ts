export type ColumnProfile = {
  name: string
  physical_type: string
  null_pct: number
  approx_distinct: number
  min: string | null
  max: string | null
  mean: string | null
  q50: string | null
}
export type Profile = { row_count: number; columns: ColumnProfile[]; preview: Record<string, string | null>[] }
export type DatasetSummary = { id: string; filename: string; row_count: number }
export type Health = { status: string; db: string; llm_provider: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  const body = await r.json()
  if (!r.ok) throw new Error(body?.detail?.code ? `${body.detail.code}: ${body.detail.message}` : r.statusText)
  return body as T
}

export const api = {
  health: () => call<Health>('/api/health'),
  datasets: () => call<DatasetSummary[]>('/api/datasets'),
  profile: (id: string) => call<Profile>(`/api/datasets/${id}/profile`),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return call<DatasetSummary & { profile: Profile }>('/api/datasets', { method: 'POST', body: form })
  },
}
