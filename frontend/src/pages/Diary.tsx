import { useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { IBookmark, IHeart } from '../components/Icons'
import { Empty, ErrorState, Modal, MovieCard, Poster, SkeletonGrid, Stars } from '../components/ui'
import { api, type Entry, type MovieCard as MC } from '../lib/api'
import { useAsync, useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'

type Kind = 'watched' | 'watchlist' | 'favorites' | 'lists'
type Item = MC & { entry: Entry }
type ListT = { id: number; name: string; description: string; is_public: boolean; count: number; posters: (string | null)[]; items?: MC[] }

const TITLES: Record<Kind, string> = { watched: 'Film günlüğüm', watchlist: 'İzleme listem', favorites: 'Favorilerim', lists: 'Listelerim' }

export default function Diary({ kind }: { kind: Kind }) {
  useTitle(TITLES[kind])
  return (
    <div className="container page stack" style={{ ['--gap' as string]: '24px' }}>
      <h1>{TITLES[kind]}</h1>
      <nav className="tabs" aria-label="Günlük bölümleri">
        <NavLink to="/diary" end className={({ isActive }) => (isActive ? 'active' : '')}>İzlenenler</NavLink>
        <NavLink to="/watchlist" className={({ isActive }) => (isActive ? 'active' : '')}>İzleme listesi</NavLink>
        <NavLink to="/favorites" className={({ isActive }) => (isActive ? 'active' : '')}>Favoriler</NavLink>
        <NavLink to="/lists" className={({ isActive }) => (isActive ? 'active' : '')}>Listeler</NavLink>
      </nav>
      {kind === 'lists' ? <Lists /> : <Entries kind={kind} />}
    </div>
  )
}

function Entries({ kind }: { kind: Exclude<Kind, 'lists'> }) {
  const [sort, setSort] = useState('recent')
  const [page, setPage] = useState(1)
  const toast = useToast()
  const res = useAsync((s) => api<{ items: Item[]; total: number }>(`/me/movies?kind=${kind}&sort=${sort}&page=${page}`, { signal: s }), [kind, sort, page])

  const patch = async (m: Item, body: Partial<Entry>) => {
    try {
      await api(`/me/movies/${m.id}`, { method: 'PUT', body })
      res.reload()
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  const empty = {
    watched: ['Günlüğün boş', 'İzlediğin filmleri işaretle; puanların önerilerini ve eşleşmelerini şekillendirir.'],
    watchlist: ['İzleme listen boş', 'Önerilerde beğendiğin filmleri “Listeye” ile buraya ekleyebilirsin.'],
    favorites: ['Henüz favorin yok', 'Film sayfasındaki kalp ile en sevdiğin filmleri seç; profilinde ve arkadaş kartında görünür.'],
  }[kind]

  return (
    <>
      <div className="spread">
        <span className="muted">{res.data ? `${res.data.total} film` : ' '}</span>
        <select className="select" style={{ width: 200, height: 38 }} value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sırala">
          <option value="recent">En son</option><option value="rating">Puanım</option><option value="title">Ada göre</option><option value="year">Yıla göre</option>
        </select>
      </div>
      {res.error && <ErrorState message={res.error} onRetry={res.reload} />}
      {res.loading && !res.data ? <SkeletonGrid /> : res.data?.items.length === 0 ? (
        <Empty title={empty[0]}><p>{empty[1]}</p><Link to="/recommend" className="btn btn-primary">Öneri al</Link></Empty>
      ) : (
        <div className="grid">
          {res.data?.items.map((m) => (
            <MovieCard key={m.id} movie={m}>
              {kind !== 'watchlist' ? (
                <>
                  <Stars size="sm" value={m.entry.rating} onChange={(v) => patch(m, { rating: v })} label={`${m.title} puanın`} />
                  {m.entry.watched_on && <span className="faint" style={{ fontSize: '0.74rem' }}>{new Date(m.entry.watched_on).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' })}</span>}
                  {m.entry.review && <p className="muted" style={{ fontSize: '0.8rem', display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>“{m.entry.review}”</p>}
                </>
              ) : (
                <div className="row" style={{ ['--gap' as string]: '6px' }}>
                  <button className="btn btn-sm" onClick={() => patch(m, { watched: true })}>İzledim</button>
                  <button className="btn btn-sm btn-ghost" aria-label="Listeden çıkar" onClick={() => patch(m, { watchlist: false })}><IBookmark width={15} height={15} /></button>
                </div>
              )}
              {kind === 'favorites' && <button className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} onClick={() => patch(m, { favorite: false })}><IHeart filled width={15} height={15} /> Çıkar</button>}
            </MovieCard>
          ))}
        </div>
      )}
      {res.data && res.data.total > 48 && (
        <div className="row" style={{ justifyContent: 'center' }}>
          <button className="btn btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Önceki</button>
          <span className="muted">{page} / {Math.ceil(res.data.total / 48)}</span>
          <button className="btn btn-sm" disabled={page * 48 >= res.data.total} onClick={() => setPage(page + 1)}>Sonraki</button>
        </div>
      )}
    </>
  )
}

function Lists() {
  const toast = useToast()
  const lists = useAsync((s) => api<ListT[]>('/me/lists', { signal: s }), [])
  const [open, setOpen] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ name: '', description: '', is_public: true })

  const create = async () => {
    try {
      await api('/me/lists', { method: 'POST', body: form })
      setCreating(false)
      setForm({ name: '', description: '', is_public: true })
      lists.reload()
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  return (
    <>
      <div><button className="btn btn-primary" onClick={() => setCreating(true)}>Yeni liste</button></div>
      {lists.error && <ErrorState message={lists.error} onRetry={lists.reload} />}
      {lists.data?.length === 0 && <Empty title="Henüz listen yok"><p>“Yağmurlu pazar filmleri” gibi kendi seçkilerini oluştur. Film sayfalarından “Listeye ekle” ile doldurabilirsin.</p></Empty>}
      <div className="cols">
        {lists.data?.map((l) => (
          <button key={l.id} className="panel stack" style={{ textAlign: 'left', cursor: 'pointer' }} onClick={() => setOpen(l.id)}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 6 }}>
              {Array.from({ length: 4 }, (_, i) => <Poster key={i} movie={{ title: l.posters[i] ? l.name : ' ', year: null, poster_url: l.posters[i] ?? null }} />)}
            </div>
            <div className="spread"><h3>{l.name}</h3><span className="faint">{l.count} film · {l.is_public ? 'Herkese açık' : 'Gizli'}</span></div>
            {l.description && <p className="muted" style={{ fontSize: '0.88rem' }}>{l.description}</p>}
          </button>
        ))}
      </div>
      {creating && (
        <Modal onClose={() => setCreating(false)} label="Yeni liste">
          <div className="stack">
            <h2>Yeni liste</h2>
            <div className="field"><label htmlFor="ln">Ad</label><input id="ln" className="input" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
            <div className="field"><label htmlFor="ld">Açıklama</label><textarea id="ld" className="textarea" maxLength={500} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            <label className="row" style={{ ['--gap' as string]: '8px' }}><input type="checkbox" checked={form.is_public} onChange={(e) => setForm({ ...form, is_public: e.target.checked })} /> Profilimde herkese açık göster</label>
            <button className="btn btn-primary" disabled={!form.name.trim()} onClick={create}>Oluştur</button>
          </div>
        </Modal>
      )}
      {open !== null && <ListView id={open} onClose={() => { setOpen(null); lists.reload() }} />}
    </>
  )
}

function ListView({ id, onClose }: { id: number; onClose: () => void }) {
  const toast = useToast()
  const l = useAsync((s) => api<ListT>(`/me/lists/${id}`, { signal: s }), [id])
  const remove = async (mid: number) => { await api(`/me/lists/${id}/items/${mid}`, { method: 'DELETE' }); l.reload() }
  const del = async () => {
    if (!confirm('Liste silinsin mi?')) return
    await api(`/me/lists/${id}`, { method: 'DELETE' })
    toast('Liste silindi')
    onClose()
  }
  return (
    <Modal onClose={onClose} label="Liste">
      <div className="stack">
        <div className="spread"><h2>{l.data?.name}</h2><button className="btn btn-sm btn-danger" onClick={del}>Sil</button></div>
        {l.data?.items?.length === 0 && <p className="faint">Liste boş. Film sayfalarından ekleyebilirsin.</p>}
        <div className="stack" style={{ ['--gap' as string]: '6px', maxHeight: 420, overflowY: 'auto' }}>
          {l.data?.items?.map((m) => (
            <div key={m.id} className="spread" style={{ flexWrap: 'nowrap' }}>
              <Link to={`/movie/${m.id}`} className="row" style={{ flexWrap: 'nowrap' }}><div style={{ width: 34 }}><Poster movie={m} /></div>{m.title} <span className="faint">{m.year}</span></Link>
              <button className="btn btn-sm btn-ghost" aria-label={`${m.title} listeden çıkar`} onClick={() => remove(m.id)}>×</button>
            </div>
          ))}
        </div>
      </div>
    </Modal>
  )
}
