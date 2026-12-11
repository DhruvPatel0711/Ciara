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
  stage?: 'preview' | 'failed'  // big CSV: head-only card while the full one builds
  run_id?: string  // preview stage: event stream of the full card
  row_count_estimated?: boolean
  error?: { code: string; message: string }
  columns: ColumnProfile[]
  preview: Record<string, string | null>[]
  warnings: Warning[]
  candidate_metrics: CandidateMetric[]
  candidate_questions: string[]
  masked_columns?: string[]  // personal columns: values shown with only the last 2 characters
  table_id?: string
  reader: { kind: string; read_path: string }
  workbook?: { tables: WorkbookTable[]; selected: string }
}
export type DatasetSummary = { id: string; filename: string; row_count: number }
export type Planner = { action: string; rules_said: string; envelope: { provider: string; model: string; latency_s?: number; sent: { columns: string[]; cell_values: boolean } } } | null
export type Effect = { kind: string; value: number | null; ci_low?: number; ci_high?: number; ci_method?: string; standardized?: { name: string; value: number | null } }
export type CompareRun = {
  kind: 'compare'
  run_id: string
  method: string
  rejected: { method: string; why: string }[]
  result: {
    n: number; n_dropped_missing_or_suppressed: number; sampled: boolean
    test: { name: string; p: number; statistic?: number }
    effect: Effect
    describe?: Record<string, string | number>[]
    posthoc?: { a: string; b: string; p: number; p_adjusted: number }[]
  }
  sentence: string
  chart: { spec: { title: string; alt_text: string }; figure: { data: Plotly.Data[]; layout: Partial<Plotly.Layout> } } | null
  warnings: Guard[]
  errors: Guard[]
  planner: Planner
  report_url: string | null
}
export type SqlRun = {
  kind: 'sql'
  run_id: string
  result: { sql: string; columns: string[]; rows: Record<string, string | number | null>[]; truncated: boolean }
  warnings: Guard[]
  planner: Planner
}
export type Run = Analysis | CompareRun | SqlRun
export type PlanAction = { action: 'aggregate'; question: string } | { action: 'compare'; outcome: string; group: string } | { action: 'sql'; sql: string; purpose: string }
export type Plan = { plan_id: string; action: PlanAction; steps: string[]; assumptions: string[]; planner: Planner }
export type Analysis = {
  kind: 'aggregate'
  planner: Planner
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
export type RunState = 'queued' | 'profiling' | 'waiting_for_user' | 'running' | 'validating' | 'complete' | 'failed' | 'cancelled'
export type RunEvent = { seq: number; state: RunState; message: string | null; pct: number | null; at: string }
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
  plan: (dataset_id: string, question: string) => call<Plan>('/api/analyses/plan', json({ dataset_id, question })),
  ask: (dataset_id: string, question: string) => call<Run | ({ kind: 'plan' } & Plan)>('/api/analyses', json({ dataset_id, question })),
  edit: (planId: string, change: { question: string } | { sql: string }) => call<Plan>(`/api/analyses/plans/${planId}/edit`, json(change)),
  approve: (planId: string) => call<Run>(`/api/analyses/plans/${planId}/approve`, { method: 'POST' }),
  cancel: (planId: string) => call<{ status: string }>(`/api/analyses/plans/${planId}/cancel`, { method: 'POST' }),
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
    return call<DatasetSummary & { run_id: string; profile: Profile }>('/api/datasets', { method: 'POST', body: form })
  },
}
