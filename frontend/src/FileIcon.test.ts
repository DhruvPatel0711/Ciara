import { expect, test } from 'vitest'
import { iconKind } from './FileIcon'

test('every file type has its own icon, case-insensitive; a database table has no extension', () => {
  const kinds = ['a.csv', 'B.TSV', 'notes.txt', 'x.xlsx', 'y.parquet', 'z.json', 'p.zip', 'orders'].map(iconKind)
  expect(kinds).toEqual(['csv', 'tsv', 'txt', 'excel', 'parquet', 'json', 'zip', 'db'])
  expect(new Set(kinds).size).toBe(8)
  expect(iconKind('odd.ext')).toBe('txt')
})
