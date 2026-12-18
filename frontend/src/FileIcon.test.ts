import { expect, test } from 'vitest'
import { iconKind } from './FileIcon'

test('iconKind picks the icon from the extension, case-insensitive, and a database table has none', () => {
  expect(['a.csv', 'B.TSV', 'x.xlsx', 'y.parquet', 'z.json', 'p.zip', 'odd.ext', 'public.orders'].map(iconKind))
    .toEqual(['table', 'table', 'sheet', 'columns', 'json', 'zip', 'table', 'table'])
  expect(iconKind('orders')).toBe('db')
})
