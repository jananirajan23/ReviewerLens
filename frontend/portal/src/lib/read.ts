/** Defensive readers for payload fragments the contract types as Record<string, unknown>. */
export type Obj = Record<string, unknown>

export const asObj = (v: unknown): Obj => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : {})
export const asList = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])
export const asObjs = (v: unknown): Obj[] => asList(v).map(asObj)
export const asText = (v: unknown): string => (typeof v === 'string' ? v.trim() : typeof v === 'number' ? String(v) : '')
export const asTexts = (v: unknown): string[] => asList(v).map(asText).filter(Boolean)
export const asNumber = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
