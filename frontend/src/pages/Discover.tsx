import { useSearchParams } from 'react-router-dom'
import { ISearch } from '../components/Icons'
import { Empty, ErrorState, MovieCard, SkeletonGrid } from '../components/ui'
import { api, qs, type MovieCard as MC } from '../lib/api'
import { ALL_GENRES, genreTr } from '../lib/format'
import { useAsync, useDebounced, useTitle } from '../lib/hooks'
import { useState } from 'react'

const SORTS = [['relevance', 'İlgili'], ['popular', 'Popüler'], ['rating', 'En yüksek puan'], ['newest', 'En yeni'], ['oldest', 'En eski']] as const

export default function Discover() {
  useTitle('Filmleri keşfet')
  const [sp, setSp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  const dq = useDebounced(q, 300)
  const genre = sp.get('genre') ?? ''
  const sort = sp.get('sort') ?? 'popular'
  const page = Number(sp.get('page') ?? 1)
  const upd = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); if (k !== 'page') n.delete('page'); setSp(n, { replace: true }) }

  const res = useAsync((s) => api<{ items: MC[]; total: number }>(`/movies/search${qs({ q: dq, genre, sort: dq && sort === 'popular' ? 'relevance' : sort, page, size: 30 })}`, { signal: s }), [dq, genre, sort, page])
  const pages = res.data ? Math.ceil(res.data.total / 30) : 1

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '26px' }}>
      <div className="stack" style={{ ['--gap' as string]: '8px' }}>
        <span className="eyebrow">13.000+ film</span>
        <h1>Filmleri keşfet</h1>
      </div>
      <div className="ask">
        <span className="lead"><ISearch /></span>
        <input className="ask-input" style={{ paddingRight: 20 }} placeholder="Film adı ara (Türkçe karakterler fark etmez)…" value={q}
          onChange={(e) => { setQ(e.target.value); upd('page', '') }} aria-label="Film adı ara" />
      </div>
      <div className="row" role="group" aria-label="Tür filtresi">
        <button className={`chip ${!genre ? 'is-on' : ''}`} onClick={() => upd('genre', '')}>Tümü</button>
        {ALL_GENRES.map((g) => <button key={g} className={`chip ${genre === g ? 'is-on' : ''}`} aria-pressed={genre === g} onClick={() => upd('genre', genre === g ? '' : g)}>{genreTr(g)}</button>)}
      </div>
      <div className="spread">
        <span className="muted" aria-live="polite">{res.data ? `${res.data.total.toLocaleString('tr-TR')} film` : ' '}</span>
        <label className="row" style={{ ['--gap' as string]: '8px' }}>
          <span className="faint" style={{ fontSize: '0.85rem' }}>Sırala</span>
          <select className="select" style={{ width: 180, height: 38 }} value={sort} onChange={(e) => upd('sort', e.target.value)}>
            {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
      </div>
      {res.error && <ErrorState message={res.error} onRetry={res.reload} />}
      {res.loading && !res.data ? <SkeletonGrid n={18} /> : res.data && res.data.items.length === 0 ? (
        <Empty title="Bu sahnede kimse yok"><p>Aramana uyan film bulamadık. Yazımı kontrol et ya da filtreleri gevşet.</p></Empty>
      ) : (
        <div className="grid" style={{ opacity: res.loading ? 0.5 : 1, transition: 'opacity .2s' }}>
          {res.data?.items.map((m) => <MovieCard key={m.id} movie={m} />)}
        </div>
      )}
      {pages > 1 && (
        <nav className="row" style={{ justifyContent: 'center' }} aria-label="Sayfalar">
          <button className="btn btn-sm" disabled={page <= 1} onClick={() => upd('page', String(page - 1))}>Önceki</button>
          <span className="muted">{page} / {pages}</span>
          <button className="btn btn-sm" disabled={page >= pages} onClick={() => upd('page', String(page + 1))}>Sonraki</button>
        </nav>
      )}
    </div>
  )
}
