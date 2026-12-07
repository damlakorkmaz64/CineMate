import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { IHeart, ISearch } from '../components/Icons'
import { ErrorState, Poster, SkeletonGrid, Stars } from '../components/ui'
import { api, type MovieCard } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ALL_GENRES, genreTr } from '../lib/format'
import { useAsync, useDebounced, useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'

const MODES = [
  { key: 'mainstream', title: 'Popüler sinema', text: 'Herkesin konuştuğu filmler' },
  { key: 'balanced', title: 'Dengeli', text: 'Biraz bilinen, biraz keşif' },
  { key: 'explorer', title: 'Kaşif', text: 'Az bilinen cevherler peşinde' },
] as const

const GOAL = 10

export default function Onboarding() {
  useTitle('Zevkini tanıyalım')
  const { me, refresh } = useAuth()
  const nav = useNavigate()
  const toast = useToast()
  const [step, setStep] = useState(0)
  const [genres, setGenres] = useState<string[]>(me?.fav_genres ?? [])
  const [mode, setMode] = useState<(typeof MODES)[number]['key']>('balanced')
  const [seed, setSeed] = useState(0)
  const [ratings, setRatings] = useState<Record<number, number>>({})
  const [favs, setFavs] = useState<number[]>([])
  const [extra, setExtra] = useState<MovieCard[]>([])
  const [q, setQ] = useState('')
  const dq = useDebounced(q, 250)
  const [busy, setBusy] = useState(false)

  const pool = useAsync((s) => api<MovieCard[]>(`/movies/onboarding?seed=${seed}`, { signal: s }), [seed])
  const search = useAsync((s) => (dq.trim().length < 2 ? Promise.resolve([] as MovieCard[]) : api<{ items: MovieCard[] }>(`/movies/search?q=${encodeURIComponent(dq)}&size=8`, { signal: s }).then((r) => r.items)), [dq])
  const n = new Set([...Object.keys(ratings).map(Number), ...favs]).size

  const toggleGenre = (g: string) => setGenres((x) => (x.includes(g) ? x.filter((y) => y !== g) : x.length < 8 ? [...x, g] : x))
  const rate = (id: number, v: number) => setRatings((r) => { const c = { ...r }; if (v) c[id] = v; else delete c[id]; return c })
  const toggleFav = (id: number) => {
    setFavs((f) => (f.includes(id) ? f.filter((x) => x !== id) : [...f, id]))
    if (!ratings[id]) rate(id, 5)
  }

  const finish = async () => {
    setBusy(true)
    try {
      await api('/me/onboarding', { method: 'POST', body: { ratings, favorites: favs, fav_genres: genres, discovery_mode: mode } })
      await refresh()
      toast('Harika! Zevk profilin hazır.')
      nav('/home', { replace: true })
    } catch (e) {
      toast((e as Error).message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const movies = [...extra, ...(pool.data ?? []).filter((m) => !extra.some((e) => e.id === m.id))]

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '28px', maxWidth: 1100 }}>
      <div className="stack" style={{ ['--gap' as string]: '10px' }}>
        <div className="ob-progress" aria-hidden><div style={{ width: step === 0 ? '30%' : `${30 + Math.min(70, (n / GOAL) * 70)}%` }} /></div>
        <span className="eyebrow">Adım {step + 1} / 2</span>
      </div>

      {step === 0 && (
        <>
          <div className="stack" style={{ ['--gap' as string]: '10px' }}>
            <h1>Merhaba {me?.display_name}. Neler seni heyecanlandırır?</h1>
            <p className="muted">Birkaç tür seç. Bu, yalnızca ilk önerilerin için bir başlangıç noktası — gerisini puanlarından öğreneceğiz.</p>
          </div>
          <div className="genre-pick" role="group" aria-label="Favori türler">
            {ALL_GENRES.map((g) => (
              <button key={g} type="button" aria-pressed={genres.includes(g)} className={genres.includes(g) ? 'is-on' : ''} onClick={() => toggleGenre(g)}>
                {genreTr(g)}
              </button>
            ))}
          </div>
          <div className="stack" style={{ ['--gap' as string]: '12px' }}>
            <h3>Nasıl bir izleyicisin?</h3>
            <div className="cols" role="radiogroup" aria-label="Keşif tercihi">
              {MODES.map((m) => (
                <button key={m.key} type="button" role="radio" aria-label={m.title} aria-checked={mode === m.key} onClick={() => setMode(m.key)}
                  className="panel" style={{ textAlign: 'left', cursor: 'pointer', borderColor: mode === m.key ? 'var(--amber)' : undefined }}>
                  <div style={{ fontWeight: 600 }}>{m.title}</div>
                  <div className="muted" style={{ fontSize: '0.88rem' }}>{m.text}</div>
                </button>
              ))}
            </div>
          </div>
          <div className="sticky-foot"><button className="btn btn-primary" disabled={!genres.length} onClick={() => setStep(1)}>Devam et</button></div>
        </>
      )}

      {step === 1 && (
        <>
          <div className="stack" style={{ ['--gap' as string]: '10px' }}>
            <h1>İzlediklerini puanla</h1>
            <p className="muted">İzlediğin filmlere yıldız ver, en sevdiklerini kalple işaretle. İzlemediklerini geç. En az 5 film yeterli; {GOAL}+ film çok daha isabetli öneriler demek.</p>
          </div>
          <div className="spread">
            <div className="ask" style={{ flex: 1, minWidth: 240 }}>
              <span className="lead"><ISearch /></span>
              <input className="ask-input" style={{ height: 50, paddingRight: 16 }} placeholder="Aklındaki bir filmi ara…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Film ara" />
              {search.data && search.data.length > 0 && (
                <ul className="panel" style={{ position: 'absolute', zIndex: 30, left: 0, right: 0, top: 56, listStyle: 'none', margin: 0, padding: 8 }}>
                  {search.data.map((m) => (
                    <li key={m.id}>
                      <button className="btn btn-ghost" style={{ width: '100%', justifyContent: 'flex-start', borderRadius: 8 }}
                        onClick={() => { setExtra((x) => [m, ...x.filter((y) => y.id !== m.id)]); setQ('') }}>
                        {m.title} <span className="faint">{m.year}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <button className="btn" onClick={() => setSeed((s) => s + 1)}>Başka filmler göster</button>
          </div>
          {pool.error && <ErrorState message={pool.error} onRetry={pool.reload} />}
          {pool.loading && !pool.data ? <SkeletonGrid cls="ob-grid" n={18} /> : (
            <div className="ob-grid">
              {movies.map((m) => (
                <div key={m.id} className={`ob-card ${ratings[m.id] ? 'rated' : ''}`}>
                  <div style={{ position: 'relative' }}>
                    <button className={`fav ${favs.includes(m.id) ? 'on' : ''}`} aria-pressed={favs.includes(m.id)} aria-label={`${m.title} favorilere ekle`} onClick={() => toggleFav(m.id)}>
                      <IHeart filled={favs.includes(m.id)} width={17} height={17} />
                    </button>
                    <Poster movie={m} />
                  </div>
                  <div style={{ fontSize: '0.85rem', fontWeight: 600, lineHeight: 1.25 }}>{m.title} <span className="faint" style={{ fontWeight: 400 }}>{m.year}</span></div>
                  <Stars value={ratings[m.id] ?? null} onChange={(v) => rate(m.id, v)} label={`${m.title} puanı`} />
                </div>
              ))}
            </div>
          )}
          <div className="sticky-foot spread">
            <button className="btn btn-ghost" onClick={() => setStep(0)}>Geri</button>
            <div className="row">
              <span className="muted" aria-live="polite">{n} film puanlandı{favs.length ? ` · ${favs.length} favori` : ''}</span>
              <button className="btn btn-primary" disabled={n < 5 || busy} onClick={finish}>
                {busy ? 'Kaydediliyor…' : n < 5 ? `${5 - n} film daha` : 'Önerilerimi göster'}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
