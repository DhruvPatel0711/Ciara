import type { Layout, Trace } from './Chart'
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
export type CandidateMetric = { id: string; name: string; formula: string; confidence: number; rationale: string; kind?: string }  // kind: sum | ratio | count_distinct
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
  ready_questions?: string[]  // questions to press, for any file
  masked_columns?: string[]  // personal columns: values shown with only the last 2 characters
  table_id?: string
  reader: { kind: string; read_path: string }
  workbook?: { tables: WorkbookTable[]; selected: string }
}
export type DatasetSummary = { id: string; filename: string; row_count: number; duplicate?: boolean }  // duplicate: another file has the same contents
/** A database connected in the app. Its password is never sent back. */
export type DbConnection = { name: string; host: string; port: number; database: string; user: string; encrypted: boolean }
export type Planner = { action: string; rules_said: string; envelope: { provider: string; model: string; latency_s?: number; sent: { columns: string[]; groups?: string[]; cell_values: boolean } } } | null
export type Effect = { kind: string; value: number | null; ci_low?: number; ci_high?: number; ci_method?: string; standardized?: { name: string; value: number | null } }
export type CompareRun = {
  kind: 'compare'
  answers?: string  // in a full analysis: the question this part answers
  plain?: string  // the result in words, without a number
  run_id: string
  method: string
  rejected: { method: string; why: string }[]
  result: {
    n: number; n_dropped_missing_or_suppressed: number; sampled: boolean
    test: { name: string; p: number; statistic?: number }
    effect: Effect
    describe?: Record<string, string | number>[]
    posthoc?: { a: string; b: string; p: number; p_adjusted: number }[]
    srm?: { p: number; observed: Record<string, number>; expected: Record<string, number> } | null
    gaps?: Record<string, Record<string, number>>  // gaps[a][b]: how far the median of b is above a
    segments?: { segment: string; a: string; b: string; mean_a: number; mean_b: number; difference: number; n: number }[]
  }
  sentence: string
  chart: { spec: { title: string; alt_text: string }; figure: { data: Trace[]; layout: Layout } } | null
  warnings: Guard[]
  errors: Guard[]
  planner: Planner
  report_url: string | null
  unit?: string | null  // the outcome unit, e.g. INR
}
export type SqlRun = {
  kind: 'sql'
  run_id: string
  result: { sql: string; columns: string[]; rows: Record<string, string | number | null>[]; truncated: boolean }
  warnings: Guard[]
  planner: Planner
}
export type CohortRun = {
  kind: 'cohort'
  run_id: string
  planner?: null
  report_url: string | null
  result: {
    columns: string[]; rows: Record<string, string | number>[]; method: string; last_month: string; total_customers: number
    pooled: { month: number; at_risk: number; active: number; retention: number }[]
    repeat?: Repeat[]  // customers who bought on at least 1, 2, 3, 4 days
  }
}
export type Bridge = { volume: number; price: number; new: number; lost: number }
export type DecompositionRun = {
  kind: 'decomposition'
  run_id: string
  planner?: null
  report_url: string | null
  result: {
    method: string; reconciled: boolean
    rows: ({ item: string; revenue_base: number; revenue_current: number; change: number } & Bridge)[]
    totals: Bridge & { base: number; current: number; change: number }
  }
}
export type UnionEntry = { column: string; target: string; status: 'same' | 'renamed' | 'suggested' | 'extra'; why?: string }
export type UnionPreview = { base: string; files: { dataset_id: string; filename: string; columns: UnionEntry[]; missing: string[] }[] }
export type CompareArgs = { outcome: string; group: string; segment?: string; expected_split?: Record<string, number> }
export type DecomposeArgs = { item: string; qty: string; revenue: string; base: [string, string]; current: [string, string]; date?: string }
export type ReportTable = { caption: string; columns: { key: string; label: string; style: string }[]; rows: Record<string, string | number | null>[] }
/** A3 tools (Bayesian A/B, difference-in-differences, codebook): engine tables plus a sentence with no number in it. */
export type ReportRun = {
  kind: 'report'
  tool: 'bayes_ab' | 'did' | 'codebook'
  run_id: string
  planner?: null
  report_url: string | null
  warnings: Guard[]
  report: { title: string; sentence: string; scope: string; tables: ReportTable[]; method: { lines: string[] }; checks: Record<string, boolean>; assumptions: string[] }
}
export type Code = { name: string; keywords: string[] }
export type CodebookDraft = { profile: { answered: number; missing: number; distinct: number }; sample_size: number; draft: { codes: Code[] }; dropped_keywords: string[]; envelope: { provider: string; model: string } }
export type DidArgs = { outcome: string; unit: string; treated: string[]; start: string; date?: string }
/** A reply in words: what was found or done, with links, a screen or tool to open, or questions to press. */
export type NoteRun = { kind: 'note'; run_id: string; title: string; lines: string[]; links: { label: string; url: string }[]; options: string[]; go: string | null; planner?: null }
export type Run = NoteRun | Analysis | CompareRun | SqlRun | CohortRun | DecompositionRun | ReportRun
export type PlanAction = { action: 'aggregate'; question: string } | { action: 'compare'; outcome: string; group: string } | { action: 'sql'; sql: string; purpose: string } | { action: 'calculate'; args: Record<string, unknown>; question: string | null } | { action: 'full' | 'dashboard' | 'pin' | 'export' | 'explain' | 'quality' | 'repeat' | 'match' | 'themes' | 'help' | 'note' }
export type Plan = { plan_id: string; action: PlanAction; steps: string[]; assumptions: string[]; planner: Planner }
export type Analysis = {
  kind: 'aggregate'
  planner: Planner
  run_id: string
  assumptions: string[]
  answers?: string | null  // in a full analysis: the question this part answers
  more?: (Analysis | CompareRun)[]  // further calculations: the AI's after seeing the totals, or the rest of a full analysis
  more_by?: 'ai' | 'rules'
  about?: string[]  // a full analysis: size, gaps and what looks unusual, in the engine's words
  result: { columns: string[]; rows: Record<string, string | number | null>[]; metadata: { metric: string; metric_id: string; pct_change?: Record<string, number | null>; model?: string; additive?: boolean; chart?: 'pie'; total?: number; format?: string; unit?: string | null; rows_in_scope?: number; shares?: Record<string, number> | null } }
  warnings?: Guard[]  // period change: PERIOD_INCOMPLETE, NO_SEASONAL_BASELINE
  chart: { spec: { title: string; alt_text: string }; figure: { data: Trace[]; layout: Layout } } | null  // a single number has none
  sentence: string
  spans?: Span[]
  checks: Record<string, boolean>
  errors: { code: string; message: string }[]
  report_url: string | null
}
/** One bound value in an answer's sentence: where it stands in the text and the raw value the engine put there. */
export type Span = { token: string; start: number; end: number; value: string | number | null; shown: string }
export type Overview = {
  metrics: { id: string; name: string; format: string }[]
  days: { day: string; values: Record<string, number> }[]
  months: { month: string; values: Record<string, number> }[]
  averages: Record<string, number>
  weekdays: { name: string; value: number }[]
  groups: { column: string; ask: string | null; rows: { name: string; rows: number; value: number }[] }[]
  asks: Record<'total' | 'month' | 'day' | 'weekday' | 'second', string | null>  // each card as a question the rules read back
  totals: Record<string, number> | null  // only for a file with nothing to draw over time
}
export type Quality = {
  rows: number; filled_share: number | null
  zones: { name: string; lo: number; hi: number; rows: number; more: number; examples: { row: number; missing: string[] }[] }[]
  columns: { name: string; filled: number; share: number }[]
}
export type WorkItem = { id: string; at: string; question: string; ask: string | null; state: 'checked' | 'waiting' | 'failed'; dataset_id: string | null
  filename: string | null; rows: number | null; problem: string | null; sentence: string | null; report_url: string | null }
export type Work = {
  total: number
  states: { name: string; count: number; share: number }[]
  files: Record<'Monthly' | 'Weekly', { count: number; delta: number; days: number; items: string[]; more: number }>
  tally: { name: string; count: number; ticks: number[]; items: string[]; more: number }[]
  recent: WorkItem[]
}
export type Stop = { kind: 'file' | 'clean' | 'side' | 'join' | 'answer' | 'report'; name: string; did: string; at: string | null; rows: number | null; from: number[] }
export type Repeat = { times: number; customers: number; left: number | null; share_of: number[] }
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
export type Retention = { days: number; runs: number; derived_files: number; bytes: number }
export type TileChange = { key: string; old: number | null; new: number | null; delta: number | null; changed: boolean }
export type TileRun = { run_id: string | null; at: string; status: 'complete' | 'failed' | 'paused'; values: Record<string, number | null>; changes: TileChange[] | null; error: Guard | null
  period?: string | null; data_ends?: string | null; shares?: Record<string, number> | null; aside?: string[]; period_moved?: { from: string | null; to: string | null }
  chart?: { spec: { title: string; alt_text: string; encoding?: { y?: { column?: string } } }; figure: { data: Trace[]; layout: Layout } } | null }
export type Tile = { id: string; title: string; kind: Run['kind']; dataset_id: string; filename: string | null; ask: string | null; runs: number; last: TileRun | null }
export type Dashboard = { id: string; name: string; last_refresh_run_id: string | null; tiles: Tile[] }
export type NewDataMode = 'replace' | 'append'
export type NewDataPreview = {
  mode: NewDataMode
  upload_sha256: string
  rows: { current: number; upload: number; duplicates: number; added: number; after: number }
  columns: { missing: string[]; added: string[]; retyped: { column: string; was: string; now: string }[] }
  pauses: Guard[]
  blocked: boolean
}
export type Watch = { path: string; kind: 'file' | 'folder' | 'postgres'; mode: NewDataMode; status: 'watching' | 'updated' | 'paused' | 'unchanged' | 'error'
  message: string | null; interval_s: number; checked_at: string | null; changed_at: string | null }
export type Health = { status: string; db: string; llm_provider: string }

/** The server's answer was no, with a reason and, for a question, others that would work. Anything else that throws is a fault. */
export type Twin = { code: 'SAME_FILE' | 'SAME_NAME'; message: string; existing: DatasetSummary; upload_sha256: string; filename: string; can_update: boolean }
export class Refusal extends Error {
  said: string
  options?: string[]
  twin?: Twin  // an upload of a file you already have
  constructor(d: { code: string; message: string; options?: string[] }) {
    super(`${d.code}: ${d.message}`)
    this.said = d.message
    this.options = d.options
    if (d.code === 'SAME_FILE' || d.code === 'SAME_NAME') this.twin = d as Twin
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init)
  const body = await r.json()
  if (!r.ok) throw body?.detail?.code ? new Refusal(body.detail) : new Error(r.statusText)
  return body as T
}

const json = (body: unknown): RequestInit => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

export const api = {
  health: () => call<Health>('/api/health'),
  retention: (days: number) => call<Retention>(`/api/retention?days=${days}`),
  removeOld: (days: number) => call<Retention>('/api/retention', json({ days })),
  datasets: () => call<DatasetSummary[]>('/api/datasets'),
  profile: (id: string) => call<Profile>(`/api/datasets/${id}/profile`),
  plan: (dataset_id: string, question: string, after?: string) => call<Plan>('/api/analyses/plan', json({ dataset_id, question, after })),
  ask: (dataset_id: string, question: string, after?: string) => call<Run | ({ kind: 'plan' } & Plan)>('/api/analyses', json({ dataset_id, question, after })),
  edit: (planId: string, change: { question: string } | { sql: string }) => call<Plan>(`/api/analyses/plans/${planId}/edit`, json(change)),
  approve: (planId: string) => call<Run>(`/api/analyses/plans/${planId}/approve`, { method: 'POST' }),
  cancel: (planId: string) => call<{ status: string }>(`/api/analyses/plans/${planId}/cancel`, { method: 'POST' }),
  chat: <M>(id: string) => call<{ messages: M[] }>(`/api/chats/${id}`),
  saveChat: (id: string, messages: unknown[]) => call<{ saved: number }>(`/api/chats/${id}`, { ...json({ messages }), method: 'PUT' }),
  deleteChat: (id: string) => call<{ deleted: string }>(`/api/chats/${id}`, { method: 'DELETE' }),
  overview: (id: string) => call<Overview>(`/api/datasets/${id}/overview`),
  quality: (id: string) => call<Quality>(`/api/datasets/${id}/quality`),
  work: () => call<Work>('/api/work'),
  route: (runId: string) => call<{ stops: Stop[] }>(`/api/analyses/${runId}/route`),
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
  compare: (dataset_id: string, args: CompareArgs) => call<CompareRun>('/api/analyses/compare', json({ dataset_id, ...args })),
  cohort: (dataset_id: string, args: { max_months: number; customer?: string; date?: string }) => call<CohortRun>('/api/analyses/cohort', json({ dataset_id, ...args })),
  decompose: (dataset_id: string, args: DecomposeArgs) => call<DecompositionRun>('/api/analyses/decompose', json({ dataset_id, ...args })),
  bayesAb: (dataset_id: string, args: { outcome: string; group: string; expected_split?: Record<string, number> }) =>
    call<ReportRun>('/api/analyses/bayes_ab', json({ dataset_id, ...args })),
  did: (dataset_id: string, args: DidArgs) => call<ReportRun>('/api/analyses/did', json({ dataset_id, ...args })),
  proposeCodebook: (dataset_id: string, column: string) => call<CodebookDraft>('/api/analyses/codebook/propose', json({ dataset_id, column })),
  applyCodebook: (dataset_id: string, column: string, codes: Code[]) => call<ReportRun>('/api/analyses/codebook', json({ dataset_id, column, codes })),
  unionPreview: (dataset_ids: string[]) => call<UnionPreview>('/api/datasets/union/preview', json({ dataset_ids })),
  union: (dataset_ids: string[], confirmed: Record<string, Record<string, string>>) =>
    call<DatasetSummary & { profile: Profile }>('/api/datasets/union', json({ dataset_ids, confirmed })),
  dashboard: () => call<Dashboard>('/api/dashboard'),
  pin: (run_id: string) => call<Tile>('/api/dashboard/tiles', json({ run_id })),
  unpin: (id: string) => call<{ removed: string }>(`/api/dashboard/tiles/${id}`, { method: 'DELETE' }),
  restoreTile: (id: string) => call<Tile>(`/api/dashboard/tiles/${id}/restore`, { method: 'POST' }),
  refresh: () => call<Dashboard>('/api/dashboard/refresh', { method: 'POST' }),
  previewNewData: (id: string, file: File, mode: NewDataMode) => {
    const form = new FormData()
    form.append('file', file)
    form.append('mode', mode)
    return call<NewDataPreview>(`/api/datasets/${id}/new-data/preview`, { method: 'POST', body: form })
  },
  applyNewData: (id: string, upload_sha256: string, mode: NewDataMode) =>
    call<NewDataPreview & { profile: Profile; refresh_run_id: string | null }>(`/api/datasets/${id}/new-data`, json({ upload_sha256, mode })),
  watch: (id: string) => call<Watch | null>(`/api/datasets/${id}/watch`),
  startWatch: (id: string, path: string, mode: NewDataMode) => call<Watch>(`/api/datasets/${id}/watch`, { ...json({ path, mode }), method: 'PUT' }),
  stopWatch: (id: string) => call<{ stopped: boolean }>(`/api/datasets/${id}/watch`, { method: 'DELETE' }),
  checkWatch: (id: string) => call<Watch>(`/api/datasets/${id}/watch/check`, { method: 'POST' }),
  deleteDataset: (id: string) => call<{ deleted: string }>(`/api/datasets/${id}`, { method: 'DELETE' }),
  connections: () => call<DbConnection[]>('/api/sources/saved'),
  testConnection: (c: DbConnection & { password: string }) => call<{ ok: true; tables: number }>('/api/sources/test', json(c)),
  saveConnection: (c: DbConnection & { password: string }) => call<DbConnection>(`/api/sources/saved/${encodeURIComponent(c.name)}`, { ...json(c), method: 'PUT' }),
  removeConnection: (name: string) => call<{ removed: string; stopped: number }>(`/api/sources/saved/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  sources: () => call<string[]>('/api/sources'),
  tables: (source: string) => call<string[]>(`/api/sources/${encodeURIComponent(source)}/tables`),
  importTable: (source: string, table: string, mode: NewDataMode) =>
    call<DatasetSummary & { profile: Profile; watch: Watch }>(`/api/sources/${encodeURIComponent(source)}/import`, json({ table, mode })),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return call<(DatasetSummary & { run_id: string; profile: Profile }) | { twin: Twin }>('/api/datasets?check=true', { method: 'POST', body: form })
      .then((r) => { if ('twin' in r) throw new Refusal(r.twin); return r })  // a question, not a fault: the screen asks it
  },
  keepBoth: (upload_sha256: string, filename: string) => call<DatasetSummary & { profile: Profile }>('/api/datasets/keep', json({ upload_sha256, filename })),
}
