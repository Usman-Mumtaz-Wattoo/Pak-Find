import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export interface CompareSelection {
  id: string
  title: string
  slug: string
}

interface CompareState {
  items: CompareSelection[]
  isSelected: (id: string) => boolean
  toggle: (item: CompareSelection) => boolean
  remove: (id: string) => void
  clear: () => void
  maxItems: number
}

const STORAGE_KEY = 'pakfind.compare'
const MAX_COMPARE = 4

const CompareContext = createContext<CompareState | null>(null)

function readInitial(): CompareSelection[] {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((x): x is CompareSelection => Boolean(x && typeof x.id === 'string' && typeof x.title === 'string'))
      .slice(0, MAX_COMPARE)
  } catch {
    return []
  }
}

export function CompareProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<CompareSelection[]>(readInitial)

  useEffect(() => {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(items))
    } catch {
      // Ignore storage quota / privacy mode errors
    }
  }, [items])

  const ids = useMemo(() => new Set(items.map((i) => i.id)), [items])
  const isSelected = useCallback((id: string) => ids.has(id), [ids])

  const toggle = useCallback((item: CompareSelection): boolean => {
    let added = false
    setItems((cur) => {
      if (cur.some((x) => x.id === item.id)) {
        added = false
        return cur.filter((x) => x.id !== item.id)
      }
      if (cur.length >= MAX_COMPARE) {
        added = false
        return cur
      }
      added = true
      return [...cur, item]
    })
    return added
  }, [])

  const remove = useCallback((id: string) => {
    setItems((cur) => cur.filter((x) => x.id !== id))
  }, [])

  const clear = useCallback(() => setItems([]), [])

  const value = useMemo<CompareState>(
    () => ({ items, isSelected, toggle, remove, clear, maxItems: MAX_COMPARE }),
    [items, isSelected, toggle, remove, clear],
  )

  return <CompareContext.Provider value={value}>{children}</CompareContext.Provider>
}

export function useCompareOptional(): CompareState | null {
  return useContext(CompareContext)
}
