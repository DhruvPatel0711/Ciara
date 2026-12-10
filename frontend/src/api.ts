export type ColumnProfile = {
  name: string
  physical_type: string
  null_pct: number
  distinct: number
  min: string | null
  max: string | null
  mean: string | null
  q50: string | null
  semantic_type: string
  role: string
  role_confidence: number
  needs_confirmation: boolean
  evidence: string[]
  unit: string | null
  additive: string
}
export type Warning = { code: string; message: string; examples?: { line: number; error: string; detail: string }[] }
export type CandidateMetric = { id: string; name: string; formula: string; confidence: number; rationale: string }
export type WorkbookTable = { id: string; sheet: string; hidden: boolean; range: string; header_rows: number; data_rows: number }
export type Profile = {
  row_count: number
  columns: ColumnProfile[]
  preview: Record<string, string | null>[]
  warnings: Warning[]
  candidate_metrics: CandidateMetric[]
  candidate_questions: string[]
  table_id?: string
  workbook?: { tables: WorkbookTable[]; selected: string }
}
export type DatasetSummary = { id: string; filename: string; row_count: number }
export type Analysis = {
  run_id: string
  assumptions: string[]
  result: { columns: string[]; rows: Record<string, string | number>[]; metadata: { metric: string; metric_id: string } }
  chart: { spec: { title: string; alt_text: string }; figure: { data: Plotly.Data[]; layout: Partial<Plotly.Layout> } }
  sentence: string
  checks: Record<string, boolean>
  errors: { code: string; message: string }[]
  report_url: string | null
}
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
  analyze: (dataset_id: string, question: string) =>
    call<Analysis>('/api/analyses', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ dataset_id, question }) }),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return call<DatasetSummary & { profile: Profile }>('/api/datasets', { method: 'POST', body: form })
  },
}
