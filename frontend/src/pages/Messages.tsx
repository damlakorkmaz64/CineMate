import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { IBack, IChat, IFilm, ISend } from '../components/Icons'
import { Avatar, Empty, ErrorState, Modal, Poster, Spinner } from '../components/ui'
import { api, type ChatMessage, type MatchSummary, type MovieCard } from '../lib/api'
import { clock, timeAgo } from '../lib/format'
import { useAsync, useDebounced, useTitle } from '../lib/hooks'
import { useRealtime } from '../lib/realtime'
import { useToast } from '../lib/toast'

export default function Messages() {
  useTitle('Mesajlar')
  const { id } = useParams()
  const { subscribe, refreshUnread } = useRealtime()
  const list = useAsync((s) => api<MatchSummary[]>('/matches', { signal: s }), [])
  useEffect(() => subscribe((e) => { if (e.type === 'message' || e.type === 'match') list.reload() }), [subscribe, list.reload])
  useEffect(() => { refreshUnread() }, [id, refreshUnread])
  const active = list.data?.find((m) => String(m.id) === id)

  return (
    <div className={`chat ${id ? 'has-thread' : ''}`}>
      <aside className="chat-list" aria-label="Sohbetler">
        <div style={{ padding: '20px 18px 10px' }}><h2>Mesajlar</h2></div>
        {list.loading && !list.data && <div style={{ padding: 20 }}><Spinner /></div>}
        {list.error && <div style={{ padding: 16 }}><ErrorState message={list.error} onRetry={list.reload} /></div>}
        {list.data?.length === 0 && <p className="faint" style={{ padding: 18 }}>Henüz eşleşmen yok. <Link to="/friends" style={{ color: 'var(--amber)' }}>Arkadaş bul</Link></p>}
        {list.data?.map((m) => (
          <Link key={m.id} to={`/messages/${m.id}`} className={`chat-item ${String(m.id) === id ? 'active' : ''}`}>
            <Avatar name={m.user.display_name} avatar={m.user.avatar} size={46} />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="spread" style={{ flexWrap: 'nowrap' }}>
                <strong style={{ fontSize: '0.95rem' }}>{m.user.display_name}</strong>
                <span className="faint" style={{ fontSize: '0.72rem' }}>{m.last_message ? timeAgo(m.last_message.created_at) : ''}</span>
              </div>
              <div className={m.unread ? '' : 'faint'} style={{ fontSize: '0.84rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', fontWeight: m.unread ? 600 : 400 }}>
                {m.last_message ? `${m.last_message.mine ? 'Sen: ' : ''}${m.last_message.body}` : 'Yeni eşleşme — merhaba de!'}
              </div>
            </div>
            {m.unread > 0 && <span className="dot" style={{ position: 'static' }}>{m.unread}</span>}
          </Link>
        ))}
      </aside>
      <section className="chat-thread">
        {id && active ? <Thread match={active} onActivity={list.reload} /> : id && list.data ? <div style={{ padding: 30 }}><ErrorState message="Bu sohbet bulunamadı." /></div> : (
          <div style={{ display: 'grid', placeItems: 'center', height: '100%', padding: 24 }}>
            <Empty title="Bir sohbet seç" icon={<IChat />}><p>Eşleştiğin kişilerle film konuş, birlikte izleyeceğiniz filmleri paylaş.</p></Empty>
          </div>
        )}
      </section>
    </div>
  )
}

function Thread({ match, onActivity }: { match: MatchSummary; onActivity: () => void }) {
  const toast = useToast()
  const { subscribe, send: wsSend, refreshUnread } = useRealtime()
  const [msgs, setMsgs] = useState<ChatMessage[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [movie, setMovie] = useState<MovieCard | null>(null)
  const [picker, setPicker] = useState(false)
  const [typing, setTyping] = useState(false)
  const [sending, setSending] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const lastTyping = useRef(0)

  useEffect(() => {
    setMsgs(null)
    api<ChatMessage[]>(`/matches/${match.id}/messages`).then(setMsgs).catch((e) => setErr(e.message))
    api(`/matches/${match.id}/read`, { method: 'POST' }).then(refreshUnread).catch(() => undefined)
  }, [match.id, refreshUnread])

  useEffect(() => subscribe((e) => {
    if (e.type === 'message') {
      const m = e.message as ChatMessage
      if (m.match_id !== match.id) return
      setMsgs((x) => (x && !x.some((y) => y.id === m.id) ? [...x, m] : x))
      setTyping(false)
      api(`/matches/${match.id}/read`, { method: 'POST' }).then(refreshUnread).catch(() => undefined)
    }
    if (e.type === 'typing' && e.match_id === match.id) {
      setTyping(true)
      window.setTimeout(() => setTyping(false), 3000)
    }
  }), [subscribe, match.id, refreshUnread])

  // Polling fallback: on serverless hosts the sender's request and the recipient's WebSocket can run on
  // different instances (the in-process hub cannot bridge them), so new messages are also fetched every few
  // seconds while the chat is open and visible.
  useEffect(() => {
    const t = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return
      api<ChatMessage[]>(`/matches/${match.id}/messages`).then((fresh) => {
        setMsgs((x) => {
          if (!x) return fresh
          const known = new Set(x.map((m) => m.id))
          const add = fresh.filter((m) => !known.has(m.id))
          const readChanged = fresh.some((m) => x.some((y) => y.id === m.id && y.read !== m.read))
          if (!add.length && !readChanged) return x
          if (add.some((m) => !m.mine)) api(`/matches/${match.id}/read`, { method: 'POST' }).then(refreshUnread).catch(() => undefined)
          const byId = new Map(fresh.map((m) => [m.id, m]))
          return [...x.map((m) => byId.get(m.id) ?? m), ...add]
        })
      }).catch(() => undefined)
    }, 4000)
    return () => window.clearInterval(t)
  }, [match.id, refreshUnread])

  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight, behavior: 'smooth' }) }, [msgs, typing])

  const send = async () => {
    const body = text.trim() || (movie ? `🎬 ${movie.title}` : '')
    if (!body) return
    setSending(true)
    try {
      const m = await api<ChatMessage>(`/matches/${match.id}/messages`, { method: 'POST', body: { body, movie_id: movie?.id ?? null } })
      setMsgs((x) => [...(x ?? []), m])
      setText('')
      setMovie(null)
      onActivity()
    } catch (e) {
      toast((e as Error).message, 'error')
    } finally {
      setSending(false)
    }
  }

  const u = match.user
  return (
    <>
      <header className="chat-head">
        <Link to="/messages" className="btn btn-icon btn-ghost" aria-label="Sohbetlere dön"><IBack /></Link>
        <Avatar name={u.display_name} avatar={u.avatar} size={40} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="row" style={{ ['--gap' as string]: '8px' }}><strong>{u.display_name}</strong>{u.is_demo && <span className="badge-demo">Demo</span>}</div>
          <div className="faint" style={{ fontSize: '0.78rem' }}>{typing ? 'yazıyor…' : `%${match.compatibility} sinema uyumu`}</div>
        </div>
        <Link to={`/matches/${match.id}`} className="btn btn-sm">Birlikte izle</Link>
      </header>
      <div className="chat-msgs" ref={box} aria-live="polite">
        {err && <ErrorState message={err} />}
        {!msgs && !err && <Spinner />}
        {msgs?.length === 0 && (
          <div className="state" style={{ margin: 'auto' }}>
            <p>{u.display_name} ile eşleştiniz. Ortak bir favori filmle başlamaya ne dersin?</p>
            {u.is_demo && <p className="faint" style={{ fontSize: '0.8rem' }}>Bu bir demo profildir; mesajlara otomatik yanıt verilmez.</p>}
          </div>
        )}
        {msgs?.map((m) => (
          <div key={m.id} className={`bubble ${m.mine ? 'mine' : ''}`}>
            {m.movie && (
              <Link to={`/movie/${m.movie.id}`} className="bubble-movie"><Poster movie={m.movie} /><div><strong style={{ fontSize: '0.85rem' }}>{m.movie.title}</strong><div style={{ fontSize: '0.72rem', opacity: 0.7 }}>{m.movie.year}</div></div></Link>
            )}
            {m.body}
            <span className="time">{clock(m.created_at)}{m.mine && m.read ? ' · görüldü' : ''}</span>
          </div>
        ))}
      </div>
      {movie && (
        <div className="row" style={{ padding: '8px 16px 0' }}>
          <span className="tag">🎬 {movie.title} paylaşılacak</span><button className="btn btn-sm btn-ghost" onClick={() => setMovie(null)}>Kaldır</button>
        </div>
      )}
      <form className="chat-compose" onSubmit={(e) => { e.preventDefault(); send() }}>
        <button type="button" className="btn btn-icon" aria-label="Film paylaş" onClick={() => setPicker(true)}><IFilm /></button>
        <input className="input" placeholder="Mesaj yaz…" maxLength={2000} value={text} aria-label="Mesaj"
          onChange={(e) => {
            setText(e.target.value)
            if (Date.now() - lastTyping.current > 2500) { lastTyping.current = Date.now(); wsSend({ type: 'typing', match_id: match.id }) }
          }} />
        <button className="btn btn-primary btn-icon" aria-label="Gönder" disabled={sending || (!text.trim() && !movie)}><ISend /></button>
      </form>
      {picker && <MoviePicker onPick={(m) => { setMovie(m); setPicker(false) }} onClose={() => setPicker(false)} />}
    </>
  )
}

function MoviePicker({ onPick, onClose }: { onPick: (m: MovieCard) => void; onClose: () => void }) {
  const [q, setQ] = useState('')
  const dq = useDebounced(q, 250)
  const res = useAsync((s) => api<{ items: MovieCard[] }>(`/movies/search?q=${encodeURIComponent(dq)}&size=8${dq ? '' : '&sort=popular'}`, { signal: s }).then((r) => r.items), [dq])
  return (
    <Modal onClose={onClose} label="Film paylaş">
      <div className="stack">
        <h2>Film paylaş</h2>
        <input className="input" autoFocus placeholder="Film ara…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Film ara" />
        <div className="stack" style={{ ['--gap' as string]: '4px', maxHeight: 340, overflowY: 'auto' }}>
          {res.data?.map((m) => (
            <button key={m.id} className="btn btn-ghost" style={{ justifyContent: 'flex-start', height: 'auto', padding: 8, borderRadius: 10 }} onClick={() => onPick(m)}>
              <div style={{ width: 34 }}><Poster movie={m} /></div>{m.title} <span className="faint">{m.year}</span>
            </button>
          ))}
        </div>
      </div>
    </Modal>
  )
}
