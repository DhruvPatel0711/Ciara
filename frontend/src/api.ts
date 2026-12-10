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
export type Fix = { label: string; operation: string; args: Record<string, unknown> }
export type Warning = { code: string; message: string; column?: string; fixes?: Fix[]; examples?: { line: number; error: string; detail: string }[] }
export type Guard = { code: string; message: string }
export type TransformPreview = {
  operation: string
  rows_in: number
  rows_out: number
  rows_removed: number
  rows_changed?: number
  values_lost?: number
  examples: { before: string | null; after: string | null }[]
  failed_examples?: string[]
  columns?: string[]
  guards: Guard[]
}
export type TransformStep = { id: string; seq: number; operation: string; args: Record<string, unknown>; status: string; rows_in: number; rows_out: number; values_lost: number | null }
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
  reader: { kind: string; read_path: string }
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
export type Relationship = {
  id: string
  left_dataset_id: string
  right_dataset_id: string
  left_filename: string
  right_filename: string
  left_column: string
  right_column: string
  cardinality: string
  confidence: number
  approved: boolean
  evidence: { distinct_left: number; distinct_right: number; overlap: number; left_in_right: number; right_in_left: number; unmatched_left_examples: string[] }
}
export type JoinPreview = {
  rows_before: number
  rows_after: number
  unmatched_left_rows: number
  totals: { measure: string; before: number; after: number }[]
  guards: (Guard & { options?: string[] })[]
}
export type Health = { status: string; db: string; llm_provider: string }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  const body = await r.json()
  if (!r.ok) throw new Error(body?.detail?.code ? `${body.detail.code}: ${body.detail.message}` : r.statusText)
  return body as T
}

const json = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const api = {
  health: () => call<Health>('/api/health'),
  datasets: () => call<DatasetSummary[]>('/api/datasets'),
  profile: (id: string) => call<Profile>(`/api/datasets/${id}/profile`),
  analyze: (dataset_id: string, question: string) => call<Analysis>('/api/analyses', json({ dataset_id, question })),
  previewTransform: (id: string, fix: Fix) => call<TransformPreview>(`/api/datasets/${id}/transforms/preview`, json(fix)),
  applyTransform: (id: string, fix: Fix, overrides: string[]) =>
    call<{ transform: TransformStep; profile: Profile }>(`/api/datasets/${id}/transforms`, json({ ...fix, overrides })),
  transforms: (id: string) => call<TransformStep[]>(`/api/datasets/${id}/transforms`),
  undo: (id: string) => call<{ profile: Profile }>(`/api/datasets/${id}/transforms/undo`, { method: 'POST' }),
  replay: (id: string) => call<{ reproducible: boolean; steps: { id: string; ok: boolean }[] }>(`/api/datasets/${id}/transforms/replay`, { method: 'POST' }),
  relationships: () => call<Relationship[]>('/api/relationships'),
  inferRelationships: () => call<Relationship[]>('/api/relationships/infer', { method: 'POST' }),
  previewJoin: (id: string) => call<JoinPreview>(`/api/relationships/${id}/preview`, { method: 'POST' }),
  approveRelationship: (id: string, overrides: string[]) => call<Relationship>(`/api/relationships/${id}/approve`, json({ overrides })),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return call<DatasetSummary & { profile: Profile }>('/api/datasets', { method: 'POST', body: form })
  },
}
