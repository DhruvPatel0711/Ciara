// One line icon per file type (lucide-style paths, 24 grid), so a list of files reads at a glance.
const PAGE = 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5'
const MARK: Record<string, string> = {
  table: 'M8 12h8M8 16h8M12 12v6',  // csv, tsv, txt
  sheet: 'M8 12h3M13 12h3M8 16h3M13 16h3',  // excel
  columns: 'M9 11v7M12 11v7M15 11v7',  // parquet
  json: 'M10 11c-1 0-1 .8-1 1.5s-.5 1.5-1 1.5c.5 0 1 .8 1 1.5s0 1.5 1 1.5M14 11c1 0 1 .8 1 1.5s.5 1.5 1 1.5c-.5 0-1 .8-1 1.5s0 1.5-1 1.5',
  zip: 'M11 3v2M11 7v2M11 11v2M10 15h2v3h-2z',
  db: 'M8 12c0-1 1.8-1.5 4-1.5s4 .5 4 1.5-1.8 1.5-4 1.5-4-.5-4-1.5zM8 12v4c0 1 1.8 1.5 4 1.5s4-.5 4-1.5v-4',
}
const KIND: Record<string, keyof typeof MARK> = {
  csv: 'table', tsv: 'table', txt: 'table', xlsx: 'sheet', xls: 'sheet', xlsm: 'sheet', parquet: 'columns', json: 'json', jsonl: 'json', zip: 'zip',
}

export function iconKind(filename: string): keyof typeof MARK {
  const ext = filename.toLowerCase().split('.').pop() ?? ''
  return filename.includes('.') ? KIND[ext] ?? 'table' : 'db'  // a database import has no extension
}

export function FileIcon({ filename }: { filename: string }) {
  return (
    <svg className="file-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" data-kind={iconKind(filename)}>
      <path d={PAGE} /><path d={MARK[iconKind(filename)]} />
    </svg>
  )
}
