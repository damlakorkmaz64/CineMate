import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { IBan, IBookmark, ISliders, ISpark } from '../components/Icons'
import { Empty, ErrorState, MovieCard, Reasons, SkeletonGrid } from '../components/ui'
import { api, type Intent, type RecItem } from '../lib/api'
import { ALL_GENRES, genreTr, LANGUAGES, langTr } from '../lib/format'
import { useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'

const EXAMPLES = [
  'Sonunda ters köşe yapan psikolojik gerilim',
  'İki saatten kısa, eğlenceli bir bilim kurgu',
  'Interstellar benzeri ama daha az bilinen',
  'Karanlık atmosferli, güçlü kadın karakterli',
  'Bugün üzgünüm, beni neşelendir',
  '90lar suç filmi, korku olmasın',
]

type F = { genres: string[]; exclude_genres: string[]; year_min?: number; year_max?: number; runtime_max?: number; languages: string[]; min_rating?: number; hidden_gems: boolean; include_watched: boolean }
const EMPTY: F = { genres: [], exclude_genres: [], languages: [], hidden_gems: false, include_watched: false }
type Res = { intent: Intent; items: RecItem[]; total_candidates: number; took_ms: number; profile_size: number }

export default function Recommend() {
  useTitle('Sana özel öneriler')
  const toast = useToast()
  const [sp, setSp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  const [f, setF] = useState<F>(EMPTY)
  const [showFilters, setShowFilters] = useState(false)
  const [res, setRes] = useState<Res | null>(null)
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [hidden, setHidden] = useState<Set<number>>(new Set())

  const run = async (query: string, filters: F, offset = 0) => {
    offset ? setMore(true) : setLoading(true)
    setErr(null)
    try {
      const r = await api<Res>('/recommendations', { method: 'POST', body: { query: query || null, ...filters, limit: 24, offset } })
      setRes((prev) => (offset && prev ? { ...r, items: [...prev.items, ...r.items] } : r))
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setLoading(false)
      setMore(false)
    }
  }

  useEffect(() => {
    run(sp.get('q') ?? '', f)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sp, f])

  const submit = (text: string) => {
    setQ(text)
    setSp(text ? { q: text } : {}, { replace: false })
  }
  const toggle = (k: 'genres' | 'exclude_genres' | 'languages', v: string) => setF((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }))

  const act = async (m: RecItem, kind: 'watchlist' | 'not_interested') => {
    try {
      await api(`/me/movies/${m.id}`, { method: 'PUT', body: { [kind]: true } })
      api('/recommendations/feedback', { method: 'POST', body: { movie_id: m.id, event: kind === 'watchlist' ? 'saved' : 'dismissed', query: q || null } }).catch(() => undefined)
      if (kind === 'not_interested') setHidden((h) => new Set(h).add(m.id))
      toast(kind === 'watchlist' ? `“${m.title}” izleme listende` : 'Anlaşıldı — benzerlerini daha az göreceksin')
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  const it = res?.intent
  const items = res?.items.filter((m) => !hidden.has(m.id)) ?? []
  const nFilters = f.genres.length + f.exclude_genres.length + f.languages.length + (f.year_min ? 1 : 0) + (f.year_max ? 1 : 0) + (f.runtime_max ? 1 : 0) + (f.min_rating ? 1 : 0) + (f.hidden_gems ? 1 : 0) + (f.include_watched ? 1 : 0)

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '24px' }}>
      <div className="stack" style={{ ['--gap' as string]: '8px' }}>
        <span className="eyebrow">Kişisel öneriler</span>
        <h1>Aklındaki filmi anlat.</h1>
      </div>
      <form className="ask" onSubmit={(e) => { e.preventDefault(); submit(q.trim()) }} role="search">
        <span className="lead"><ISpark /></span>
        <input className="ask-input" maxLength={300} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nasıl bir film istiyorsun? Türkçe ya da İngilizce yazabilirsin…" aria-label="Doğal dilde film isteği" />
        <button className="btn btn-primary go" aria-label="Öner"><span>Öner</span><ISpark /></button>
      </form>
      <div className="row" style={{ ['--gap' as string]: '8px' }}>
        {EXAMPLES.map((e) => <button key={e} className="chip" onClick={() => submit(e)}>{e}</button>)}
        <button className={`chip ${showFilters || nFilters ? 'is-on' : ''}`} onClick={() => setShowFilters((s) => !s)} aria-expanded={showFilters}>
          <ISliders width={15} height={15} /> Filtreler{nFilters ? ` (${nFilters})` : ''}
        </button>
      </div>

      {showFilters && (
        <section className="panel stack" aria-label="Gelişmiş filtreler">
          <div className="stack" style={{ ['--gap' as string]: '8px' }}>
            <span className="faint" style={{ fontSize: '0.8rem' }}>Türler (bir kez: dahil et · iki kez: hariç tut)</span>
            <div className="row" style={{ ['--gap' as string]: '6px' }}>
              {ALL_GENRES.map((g) => {
                const inc = f.genres.includes(g), exc = f.exclude_genres.includes(g)
                return (
                  <button key={g} className={`chip ${inc ? 'is-on' : ''}`} style={exc ? { borderColor: 'var(--ember)', color: '#ff9a88', textDecoration: 'line-through' } : undefined}
                    aria-label={`${genreTr(g)}: ${inc ? 'dahil' : exc ? 'hariç' : 'nötr'}`}
                    onClick={() => (inc ? (toggle('genres', g), toggle('exclude_genres', g)) : exc ? toggle('exclude_genres', g) : toggle('genres', g))}>
                    {genreTr(g)}
                  </button>
                )
              })}
            </div>
          </div>
          <div className="filters">
            <div className="field"><label htmlFor="ymin">Yıl (en erken)</label><input id="ymin" type="number" className="input" min={1900} max={2030} value={f.year_min ?? ''} onChange={(e) => setF({ ...f, year_min: e.target.value ? Number(e.target.value) : undefined })} /></div>
            <div className="field"><label htmlFor="ymax">Yıl (en geç)</label><input id="ymax" type="number" className="input" min={1900} max={2030} value={f.year_max ?? ''} onChange={(e) => setF({ ...f, year_max: e.target.value ? Number(e.target.value) : undefined })} /></div>
            <div className="field">
              <label htmlFor="rt">En fazla süre</label>
              <select id="rt" className="select" value={f.runtime_max ?? ''} onChange={(e) => setF({ ...f, runtime_max: e.target.value ? Number(e.target.value) : undefined })}>
                <option value="">Fark etmez</option><option value="90">90 dk</option><option value="105">1 sa 45 dk</option><option value="120">2 saat</option><option value="150">2,5 saat</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="mr">En düşük izleyici puanı</label>
              <select id="mr" className="select" value={f.min_rating ?? ''} onChange={(e) => setF({ ...f, min_rating: e.target.value ? Number(e.target.value) : undefined })}>
                <option value="">Fark etmez</option><option value="3.5">3,5+</option><option value="3.8">3,8+</option><option value="4">4,0+</option>
              </select>
            </div>
          </div>
          <div className="stack" style={{ ['--gap' as string]: '8px' }}>
            <span className="faint" style={{ fontSize: '0.8rem' }}>Orijinal dil</span>
            <div className="row" style={{ ['--gap' as string]: '6px' }}>
              {LANGUAGES.map((l) => <button key={l} className={`chip ${f.languages.includes(l) ? 'is-on' : ''}`} aria-pressed={f.languages.includes(l)} onClick={() => toggle('languages', l)}>{langTr(l)}</button>)}
            </div>
          </div>
          <div className="row">
            <label className="row" style={{ ['--gap' as string]: '8px' }}><input type="checkbox" checked={f.hidden_gems} onChange={(e) => setF({ ...f, hidden_gems: e.target.checked })} /> Yalnızca az bilinen cevherler</label>
            <label className="row" style={{ ['--gap' as string]: '8px' }}><input type="checkbox" checked={f.include_watched} onChange={(e) => setF({ ...f, include_watched: e.target.checked })} /> İzlediklerimi de göster</label>
            <button className="btn btn-sm btn-ghost" onClick={() => setF(EMPTY)} style={{ marginLeft: 'auto' }}>Filtreleri temizle</button>
          </div>
        </section>
      )}

      {it && (it.genres.length || it.themes.length || it.references.length || it.runtime_max || it.year_min || it.mood || it.hidden_gems || it.languages.length || it.exclude_genres.length) ? (
        <div className="intent" aria-label="Anladıklarımız">
          <span className="faint">Anladığım:</span>
          {it.references.map((r) => <span key={r} className="tag">“{r}” benzeri</span>)}
          {it.genres.map((g) => <span key={g} className="tag">{genreTr(g)}</span>)}
          {it.exclude_genres.map((g) => <span key={g} className="tag" style={{ textDecoration: 'line-through' }}>{genreTr(g)}</span>)}
          {it.runtime_max && <span className="tag">≤ {it.runtime_max} dk</span>}
          {(it.year_min || it.year_max) && <span className="tag">{it.year_min ?? '…'}–{it.year_max ?? '…'}</span>}
          {it.languages.map((l) => <span key={l} className="tag">{langTr(l)}</span>)}
          {it.mood === 'uplift' && <span className="tag">moral yükseltici</span>}
          {it.hidden_gems && <span className="tag">az bilinen</span>}
          {it.themes.slice(0, 5).map((t) => <span key={t} className="tag">{t}</span>)}
        </div>
      ) : null}

      {err && <ErrorState message={err} onRetry={() => run(sp.get('q') ?? '', f)} />}
      {loading ? <SkeletonGrid cls="reco-grid" n={12} /> : res && items.length === 0 ? (
        <Empty title="Bu kriterlere uyan film kalmadı">
          <p>Filtreler çok dar olabilir ya da uyan filmlerin hepsini izlemişsin. Bir filtreyi kaldırmayı ya da isteğini farklı ifade etmeyi dene.</p>
          {nFilters > 0 && <button className="btn" onClick={() => setF(EMPTY)}>Filtreleri temizle</button>}
        </Empty>
      ) : (
        <>
          {res && <p className="faint" style={{ fontSize: '0.8rem' }}>{res.total_candidates.toLocaleString('tr-TR')} uygun film arasından sıralandı · {res.took_ms} ms{res.profile_size < 10 ? ' · Daha fazla puan verdikçe öneriler kişiselleşir' : ''}</p>}
          <div className="reco-grid">
            {items.map((m) => (
              <MovieCard key={m.id} movie={m} match={m.match}>
                <Reasons reasons={m.reasons} />
                <div className="row" style={{ ['--gap' as string]: '6px' }}>
                  <button className="btn btn-sm" onClick={() => act(m, 'watchlist')} aria-label={`${m.title} izleme listesine ekle`}><IBookmark width={15} height={15} /> Listeye</button>
                  <button className="btn btn-sm btn-ghost" onClick={() => act(m, 'not_interested')} aria-label={`${m.title} ilgilenmiyorum`} title="İlgilenmiyorum"><IBan width={15} height={15} /></button>
                </div>
              </MovieCard>
            ))}
          </div>
          {res && res.items.length < res.total_candidates && res.items.length < 200 && (
            <div style={{ display: 'grid', placeItems: 'center' }}>
              <button className="btn" disabled={more} onClick={() => run(sp.get('q') ?? '', f, res.items.length)}>{more ? 'Yükleniyor…' : 'Daha fazla öneri'}</button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
