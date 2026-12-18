// A document icon per file type, big enough to scan in a grid: a tinted page with a folded corner, the type's mark, and
// its name on a coloured band. Each type turns the palette's action hue by its own step, so the set follows the theme.
const KINDS = {
  csv: ['CSV', 0, 'M16 22h16M16 29h16M16 36h16M24 22v14'],
  tsv: ['TSV', 45, 'M16 22h6M28 22h4M16 29h6M28 29h4M16 36h6M28 36h4'],
  txt: ['TXT', 90, 'M16 22h16M16 29h16M16 36h9'],
  excel: ['XLSX', 135, 'M18 22l12 14M30 22L18 36'],
  parquet: ['PARQ', 180, 'M17 22v14M24 22v14M31 22v14'],
  json: ['JSON', 225, 'M20 21c-3 0-1 8-4 8 3 0 1 8 4 8M28 21c3 0 1 8 4 8-3 0-1 8-4 8'],
  zip: ['ZIP', 270, 'M24 8v4M24 15v4M24 22v4M21 29h6v8h-6z'],
  db: ['DB', 315, 'M16 23c0-2.5 16-2.5 16 0s-16 2.5-16 0zM16 23v11c0 2.5 16 2.5 16 0V23M16 28.5c0 2.5 16 2.5 16 0'],
} as const
export type FileKind = keyof typeof KINDS
const EXT: Record<string, FileKind> = { csv: 'csv', tsv: 'tsv', txt: 'txt', xlsx: 'excel', xls: 'excel', xlsm: 'excel', parquet: 'parquet', json: 'json', jsonl: 'json', zip: 'zip' }

export function iconKind(filename: string): FileKind {
  if (!filename.includes('.')) return 'db'  // a database import has no extension
  return EXT[filename.toLowerCase().split('.').pop()!] ?? 'txt'
}

export function FileIcon({ filename }: { filename: string }) {
  const kind = iconKind(filename), [label, turn, mark] = KINDS[kind]
  return (
    <svg className="file-icon" viewBox="0 0 48 60" aria-hidden="true" data-kind={kind} style={{ '--turn': turn } as React.CSSProperties}>
      <path className="page" d="M8 2h22l14 14v38a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4V6a4 4 0 0 1 4-4z" />
      <path className="fold" d="M30 2l14 14H33a3 3 0 0 1-3-3z" />
      <path className="mark" d={mark} />
      <rect className="band" x="0" y="42" width="38" height="13" rx="3" />
      <text x="19" y="51.8" textAnchor="middle">{label}</text>
    </svg>
  )
}
