/**
 * Turns an audit event's free-form `data` into rows a person can scan.
 *
 * The backend writes several shapes: `{ old, new, ... }`, `{ before, after }`, per-field
 * `{ enabled: { old, new } }`, and plain context such as `{ format: "xlsx" }`. This walks any of
 * them and returns changed fields (old → new) plus everything else as context.
 */

export type ChangeRow = { key: string; before: string | null; after: string | null }
export type ContextRow = { key: string; value: string }
export type DataSummary = { changes: ChangeRow[]; context: ContextRow[]; unchanged: number }

/** What an empty value is called everywhere in the audit log. */
export const NOT_SET = 'Not set'

const OLD_KEYS = ['old', 'before']
const NEW_KEYS = ['new', 'after']
const MAX_DEPTH = 5

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function show(v: unknown): string {
  if (v === null || v === undefined) return NOT_SET
  if (typeof v === 'string') return v === '' ? '(empty text)' : v
  if (Array.isArray(v)) return v.every((x) => typeof x !== 'object' || x === null) ? v.map(show).join(', ') || '(none)' : JSON.stringify(v)
  return String(v)
}

/** Leaf values by dotted path, in insertion order. */
function leaves(v: unknown, prefix: string, out: Map<string, string>, depth = 0): Map<string, string> {
  if (isRecord(v) && depth < MAX_DEPTH) {
    const entries = Object.entries(v)
    if (!entries.length && prefix) out.set(prefix, '(none)')
    for (const [k, child] of entries) leaves(child, prefix ? `${prefix}.${k}` : k, out, depth + 1)
  } else {
    out.set(prefix || 'value', isRecord(v) ? JSON.stringify(v) : show(v))
  }
  return out
}

const pick = (o: Record<string, unknown>, keys: string[]) => keys.find((k) => k in o)

function walk(v: unknown, prefix: string, acc: { changes: ChangeRow[]; context: ContextRow[]; unchanged: number }, depth = 0) {
  if (!isRecord(v) || depth >= MAX_DEPTH) {
    acc.context.push({ key: prefix || 'value', value: isRecord(v) ? JSON.stringify(v) : show(v) })
    return
  }
  const oldKey = pick(v, OLD_KEYS)
  const newKey = pick(v, NEW_KEYS)
  if (oldKey || newKey) {
    const before = oldKey ? leaves(v[oldKey], '', new Map()) : new Map<string, string>()
    const after = newKey ? leaves(v[newKey], '', new Map()) : new Map<string, string>()
    // A bare scalar on both sides ("value") is reported under the parent's key.
    const label = (k: string) => (k === 'value' ? prefix || 'value' : prefix ? `${prefix}.${k}` : k)
    for (const k of new Set([...before.keys(), ...after.keys()])) {
      const b = before.get(k) ?? null
      const a = after.get(k) ?? null
      if (b === a) acc.unchanged++
      else acc.changes.push({ key: label(k), before: b, after: a })
    }
    for (const [k, child] of Object.entries(v)) {
      if (k !== oldKey && k !== newKey) walk(child, prefix ? `${prefix}.${k}` : k, acc, depth + 1)
    }
    return
  }
  for (const [k, child] of Object.entries(v)) walk(child, prefix ? `${prefix}.${k}` : k, acc, depth + 1)
}

export function summariseData(data: unknown): DataSummary {
  const acc: DataSummary = { changes: [], context: [], unchanged: 0 }
  if (isRecord(data) && Object.keys(data).length) walk(data, '', acc)
  return acc
}

export const hasData = (data: unknown): boolean => isRecord(data) && Object.keys(data).length > 0
