/** Client-side table downloads (CSV and XLSX). Values stay exact numbers; nothing is rounded. */
import { tr } from '#/lib/i18n'

export type Cell = string | number | null

function saveBlob(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = fileName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const csvEscape = (v: Cell) => {
  if (v === null || v === undefined) return ''
  const s = String(v)
  return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export function downloadCsv(rows: Cell[][], fileName: string) {
  // BOM so spreadsheet apps read UTF-8 correctly
  const text = `﻿${rows.map((r) => r.map(csvEscape).join(',')).join('\r\n')}\r\n`
  saveBlob(new Blob([text], { type: 'text/csv;charset=utf-8' }), fileName)
}

export async function downloadXlsx(rows: Cell[][], fileName: string, sheet = tr('Data', 'Daten')) {
  const { default: writeExcelFile } = await import('write-excel-file/universal')
  const data = rows.map((r, i) =>
    r.map((v) =>
      v === null || v === undefined
        ? null
        : typeof v === 'number'
          ? { type: Number, value: v }
          : { type: String, value: v, fontWeight: i === 0 ? ('bold' as const) : undefined },
    ),
  )
  // biome-ignore lint/suspicious/noExplicitAny: library cell typing is broader than our Cell type
  const blob = await writeExcelFile(data as any, { sheet }).toBlob()
  saveBlob(blob, fileName)
}

export const slugFile = (...parts: (string | number | undefined)[]) =>
  parts.filter(Boolean).join('-').toLowerCase().replace(/[^a-z0-9.-]+/g, '-').replace(/-+/g, '-')
