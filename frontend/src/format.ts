const num = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 })
const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 })

/** A cell value for display: plain numbers in en-IN grouping, with ₹ when the column's unit is INR. Dates, codes and
 * other text stay as they are. */
export function cellText(v: unknown, unit?: string | null): string {
  if (v === null || v === undefined || v === '') return '—'
  const s = String(v)
  if (!/^-?\d+(\.\d+)?$/.test(s.trim())) return s
  return (unit?.toUpperCase() === 'INR' ? inr : num).format(Number(s))
}

/** DuckDB type names in plain words. */
export function typeText(t: string): string {
  const u = t.toUpperCase()
  if (/INT|DOUBLE|FLOAT|DECIMAL|REAL|NUMERIC/.test(u)) return 'number'
  if (/TIMESTAMP|DATE/.test(u)) return u.startsWith('DATE') ? 'date' : 'date and time'
  if (u.startsWith('BOOL')) return 'yes / no'
  if (/VARCHAR|TEXT|STRING/.test(u)) return 'text'
  return t.toLowerCase()
}
