import { useCallback, useEffect, useState } from 'react'

const STORAGE_KEY = 'finquant-watchlist-v1'
const DEFAULT_SYMBOLS: string[] = []

export function readWatchlist(): string[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return DEFAULT_SYMBOLS
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed)) {
      return Array.from(
        new Set(parsed.map((x) => String(x).trim().toUpperCase()).filter(Boolean)),
      ).slice(0, 50)
    }
  } catch {
    // ignore storage errors
  }
  return DEFAULT_SYMBOLS
}

export function writeWatchlist(items: string[]): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(items))
  } catch {
    // ignore storage errors
  }
}

export function useWatchlist() {
  const [symbols, setSymbols] = useState<string[]>(() => readWatchlist())

  useEffect(() => {
    writeWatchlist(symbols)
  }, [symbols])

  const has = useCallback(
    (sym: string) => symbols.includes(sym.trim().toUpperCase()),
    [symbols],
  )

  const add = useCallback((sym: string) => {
    const clean = sym.trim().toUpperCase()
    if (!clean) return
    setSymbols((prev) => (prev.includes(clean) ? prev : [...prev, clean]))
  }, [])

  const remove = useCallback((sym: string) => {
    const clean = sym.trim().toUpperCase()
    setSymbols((prev) => prev.filter((s) => s !== clean))
  }, [])

  const toggle = useCallback((sym: string) => {
    const clean = sym.trim().toUpperCase()
    if (!clean) return
    setSymbols((prev) =>
      prev.includes(clean) ? prev.filter((s) => s !== clean) : [...prev, clean],
    )
  }, [])

  const move = useCallback((sym: string, direction: -1 | 1) => {
    const clean = sym.trim().toUpperCase()
    setSymbols((prev) => {
      const idx = prev.indexOf(clean)
      const target = idx + direction
      if (idx === -1 || target < 0 || target >= prev.length) return prev
      const copy = [...prev]
      const [item] = copy.splice(idx, 1)
      copy.splice(target, 0, item)
      return copy
    })
  }, [])

  return { symbols, has, add, remove, toggle, move }
}
