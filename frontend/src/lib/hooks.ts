import { useCallback, useEffect, useRef, useState } from 'react'

export type Async<T> = { data: T | undefined; error: string | null; loading: boolean; reload: () => void; setData: (d: T) => void }

/** Minimal data-fetching hook with abort-on-change and manual reload. */
export function useAsync<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[]): Async<T> {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  const fnRef = useRef(fn)
  fnRef.current = fn

  useEffect(() => {
    const ctl = new AbortController()
    setLoading(true)
    setError(null)
    fnRef
      .current(ctl.signal)
      .then((d) => !ctl.signal.aborted && setData(d))
      .catch((e: Error) => !ctl.signal.aborted && e.name !== 'AbortError' && setError(e.message || 'Bir hata oluştu'))
      .finally(() => !ctl.signal.aborted && setLoading(false))
    return () => ctl.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { data, error, loading, reload, setData }
}

export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · CineMate` : 'CineMate'
  }, [title])
}
