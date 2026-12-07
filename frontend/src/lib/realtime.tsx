import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api, type MatchSummary } from './api'
import { useAuth } from './auth'

type Event = { type: string; [k: string]: unknown }
type Listener = (e: Event) => void

type RT = { subscribe: (fn: Listener) => () => void; unread: number; refreshUnread: () => void; send: (e: Event) => void; connected: boolean }
const Ctx = createContext<RT>({ subscribe: () => () => undefined, unread: 0, refreshUnread: () => undefined, send: () => undefined, connected: false })

/** One WebSocket per signed-in tab; reconnects with backoff and fans events out to subscribers. */
export function RealtimeProvider({ children }: { children: ReactNode }) {
  const { me } = useAuth()
  const listeners = useRef(new Set<Listener>())
  const wsRef = useRef<WebSocket | null>(null)
  const [unread, setUnread] = useState(0)
  const [connected, setConnected] = useState(false)

  const refreshUnread = useCallback(() => {
    if (!me) return
    api<MatchSummary[]>('/matches')
      .then((ms) => setUnread(ms.reduce((a, m) => a + m.unread, 0)))
      .catch(() => undefined)
  }, [me])

  useEffect(() => {
    if (!me) return
    let stop = false
    let retry = 0
    let timer: number | undefined
    let ping: number | undefined
    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${location.host}/ws`)
      wsRef.current = ws
      ws.onopen = () => {
        retry = 0
        setConnected(true)
        ping = window.setInterval(() => ws.readyState === 1 && ws.send(JSON.stringify({ type: 'ping' })), 45000)
      }
      ws.onmessage = (m) => {
        try {
          const e = JSON.parse(m.data) as Event
          if (e.type === 'message') setUnread((u) => u + 1)
          listeners.current.forEach((fn) => fn(e))
        } catch {
          /* ignore */
        }
      }
      ws.onclose = () => {
        setConnected(false)
        window.clearInterval(ping)
        if (!stop) timer = window.setTimeout(connect, Math.min(15000, 1000 * 2 ** retry++))
      }
    }
    connect()
    refreshUnread()
    // fallback for hosts where the WebSocket may live on another instance than the sender (serverless)
    const poll = window.setInterval(() => { if (document.visibilityState === 'visible') refreshUnread() }, 30000)
    return () => {
      stop = true
      window.clearInterval(poll)
      window.clearTimeout(timer)
      window.clearInterval(ping)
      wsRef.current?.close()
    }
  }, [me, refreshUnread])

  const subscribe = useCallback((fn: Listener) => {
    listeners.current.add(fn)
    return () => {
      listeners.current.delete(fn)
    }
  }, [])
  const send = useCallback((e: Event) => {
    if (wsRef.current?.readyState === 1) wsRef.current.send(JSON.stringify(e))
  }, [])

  return <Ctx.Provider value={{ subscribe, unread, refreshUnread, send, connected }}>{children}</Ctx.Provider>
}

export const useRealtime = () => useContext(Ctx)
