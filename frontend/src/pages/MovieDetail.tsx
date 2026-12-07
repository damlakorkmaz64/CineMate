import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { IBan, IBookmark, ICheck, IEye, IHeart, IPlus } from '../components/Icons'
import { Avatar, ErrorState, Modal, MovieCard, Poster, Rail, Spinner, Stars } from '../components/ui'
import { api, type Entry, type MovieFull, type RecItem } from '../lib/api'
import { useAuth } from '../lib/auth'
import { genreTr, langTr, runtime, timeAgo } from '../lib/format'
import { useAsync, useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'

const EMPTY_ENTRY = (movie_id: number): Entry => ({
  movie_id, watched: false, watched_on: null, rating: null, favorite: false, watchlist: false, not_interested: false, review: null, updated_at: null,
})

type ListLite = { id: number; name: string; count: number }

export default function MovieDetail() {
  const { id } = useParams()
  const { me, loading: authLoading } = useAuth()
  const toast = useToast()
  const movie = useAsync((s) => api<MovieFull>(`/movies/${id}`, { signal: s }), [id])
  const similar = useAsync((s) => api<RecItem[]>(`/movies/${id}/similar`, { signal: s }), [id])
  const [entry, setEntry] = useState<Entry | null>(null)
  const [review, setReview] = useState('')
  const [listOpen, setListOpen] = useState(false)
  useTitle(movie.data?.title ?? 'Film')

  useEffect(() => {
    setEntry(movie.data?.my ?? null)
    setReview(movie.data?.my?.review ?? '')
    window.scrollTo({ top: 0 })
  }, [movie.data])

  useEffect(() => {
    if (me && id) api('/recommendations/feedback', { method: 'POST', body: { movie_id: Number(id), event: 'opened' } }).catch(() => undefined)
  }, [me, id])

  const seq = useRef(0)
  const update = async (patch: Partial<Entry> & { review?: string }, msg?: string) => {
    if (!me) return toast('Bunun için giriş yapmalısın', 'error')
    const mine = ++seq.current
    const before = entry
    // optimistic: the UI reflects the change at once; only the latest request's answer is applied, so
    // quick successive changes (e.g. arrow keys on the stars) cannot be reverted by a slower response
    setEntry((cur) => ({ ...(cur ?? EMPTY_ENTRY(Number(id))), ...patch, ...(patch.rating ? { watched: true } : {}) }))
    try {
      const e = await api<Entry>(`/me/movies/${id}`, { method: 'PUT', body: patch })
      if (mine === seq.current) setEntry(e)
      if (msg) toast(msg)
    } catch (e) {
      if (mine === seq.current) setEntry(before)
      toast((e as Error).message, 'error')
    }
  }

  if (movie.error) return <div className="container page"><ErrorState message={movie.error} onRetry={movie.reload} /></div>
  if (!movie.data) return <div className="container page" style={{ display: 'grid', placeItems: 'center' }}><Spinner /></div>
  const m = movie.data
  const facts: [string, string | null][] = [
    ['Yönetmen', m.directors.join(', ') || null], ['Süre', runtime(m.runtime)], ['Dil', m.language ? langTr(m.language) : null],
    ['Ülke', m.countries.join(', ') || null], ['İzleyici puanı', `${m.avg_rating.toFixed(1)} / 5 · ${m.num_ratings.toLocaleString('tr-TR')} oy`],
    ['Orijinal ad', m.original_title && m.original_title !== m.title ? m.original_title : null],
  ]

  return (
    <div>
      <section className="backdrop">
        {m.poster_url && <div className="backdrop-img" style={{ backgroundImage: `url("${m.poster_url}")` }} />}
        <div className="container detail">
          <Poster movie={m} eager />
          <div className="stack" style={{ ['--gap' as string]: '20px' }}>
            <div className="stack" style={{ ['--gap' as string]: '10px' }}>
              <div className="row">{m.genres.filter((g) => g !== 'IMAX').map((g) => <Link key={g} to={`/discover?genre=${g}`} className="tag">{genreTr(g)}</Link>)}</div>
              <h1>{m.title} {m.year && <span className="faint" style={{ fontWeight: 300 }}>{m.year}</span>}</h1>
            </div>
            {m.overview ? <p className="muted" style={{ maxWidth: 720, fontSize: '1.02rem' }}>{m.overview.length > 900 ? `${m.overview.slice(0, 900)}…` : m.overview}</p>
              : <p className="faint">Bu film için özet bulunamadı.</p>}
            {m.themes.length > 0 && (
              <div className="row" aria-label="Temalar" style={{ ['--gap' as string]: '6px' }}>
                {m.themes.slice(0, 8).map((t) => <Link key={t} to={`/recommend?q=${encodeURIComponent(t)}`} className="chip static" style={{ cursor: 'pointer' }}>{t}</Link>)}
              </div>
            )}
            <dl className="facts" style={{ margin: 0 }}>
              {facts.filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
            </dl>
            {m.cast.length > 0 && <p className="muted" style={{ fontSize: '0.9rem' }}><span className="faint">Oyuncular: </span>{m.cast.slice(0, 8).join(', ')}</p>}

            {me ? (
              <div className="actionbar" aria-label="Film işlemleri">
                <Stars value={entry?.rating ?? null} onChange={authLoading ? undefined : (v) => update({ rating: v }, v ? `${v} yıldız verdin` : 'Puan kaldırıldı')} label="Puanın" />
                <button className={`btn btn-sm ${entry?.watched ? 'is-on' : ''}`} aria-pressed={!!entry?.watched} onClick={() => update({ watched: !entry?.watched }, entry?.watched ? 'İzlenenlerden çıkarıldı' : 'Günlüğüne eklendi')}>
                  {entry?.watched ? <ICheck /> : <IEye />} {entry?.watched ? 'İzledim' : 'İzledim olarak işaretle'}
                </button>
                <button className={`btn btn-sm ${entry?.favorite ? 'is-on' : ''}`} aria-pressed={!!entry?.favorite} onClick={() => update({ favorite: !entry?.favorite }, entry?.favorite ? 'Favorilerden çıkarıldı' : 'Favorilere eklendi')}>
                  <IHeart filled={!!entry?.favorite} /> Favori
                </button>
                {!entry?.watched && (
                  <button className={`btn btn-sm ${entry?.watchlist ? 'is-on' : ''}`} aria-pressed={!!entry?.watchlist} onClick={() => update({ watchlist: !entry?.watchlist }, entry?.watchlist ? 'İzleme listesinden çıkarıldı' : 'İzleme listene eklendi')}>
                    <IBookmark filled={!!entry?.watchlist} /> İzleyeceğim
                  </button>
                )}
                <button className="btn btn-sm" onClick={() => setListOpen(true)}><IPlus /> Listeye ekle</button>
                <button className={`btn btn-sm btn-ghost ${entry?.not_interested ? 'is-on' : ''}`} aria-pressed={!!entry?.not_interested} title="Bu tür filmleri daha az öner"
                  onClick={() => update({ not_interested: !entry?.not_interested }, entry?.not_interested ? 'Tekrar önerilebilir' : 'Anlaşıldı, buna benzerleri daha az önereceğiz')}>
                  <IBan /> İlgilenmiyorum
                </button>
              </div>
            ) : (
              <div className="actionbar"><Link to="/login" className="btn btn-primary btn-sm">Puanlamak için giriş yap</Link></div>
            )}
          </div>
        </div>
      </section>

      <div className="container stack" style={{ ['--gap' as string]: '48px', paddingBottom: 120 }}>
        {me && (
          <section className="stack" style={{ ['--gap' as string]: '12px', maxWidth: 760 }}>
            <h2>Yorumun</h2>
            <textarea className="textarea" maxLength={5000} placeholder="Film hakkında ne düşündün? (Spoiler vermemeye çalış)" value={review} onChange={(e) => setReview(e.target.value)} aria-label="Yorumun" />
            <div className="row">
              <button className="btn btn-sm btn-primary" disabled={review === (entry?.review ?? '')} onClick={() => update({ review }, 'Yorumun kaydedildi')}>Kaydet</button>
              {entry?.review && <button className="btn btn-sm btn-ghost" onClick={() => { setReview(''); update({ review: '' }, 'Yorum silindi') }}>Sil</button>}
            </div>
          </section>
        )}

        {similar.data && similar.data.length > 0 && (
          <Rail title="Buna benzer filmler">
            {similar.data.map((s) => <MovieCard key={s.id} movie={s}><span className="faint" style={{ fontSize: '0.75rem' }}>%{s.similarity} tematik benzerlik</span></MovieCard>)}
          </Rail>
        )}

        <section className="stack" style={{ ['--gap' as string]: '16px', maxWidth: 760 }}>
          <h2>Topluluk yorumları</h2>
          {m.reviews.length === 0 ? <p className="faint">Henüz yorum yok. İlk yorumu sen yaz.</p> : m.reviews.map((r, i) => (
            <article key={i} className="row" style={{ alignItems: 'flex-start', ['--gap' as string]: '14px' }}>
              <Avatar name={r.display_name} avatar={r.avatar} size={38} />
              <div className="stack" style={{ ['--gap' as string]: '4px', flex: 1 }}>
                <div className="row" style={{ ['--gap' as string]: '10px' }}>
                  <Link to={`/u/${r.username}`} style={{ fontWeight: 600 }}>{r.display_name}</Link>
                  {r.rating && <Stars value={r.rating} size="sm" />}
                  <span className="faint" style={{ fontSize: '0.78rem' }}>{timeAgo(r.updated_at)}</span>
                </div>
                <p style={{ whiteSpace: 'pre-wrap' }}>{r.review}</p>
              </div>
            </article>
          ))}
        </section>

        <p className="faint" style={{ fontSize: '0.75rem' }}>
          Veriler: MovieLens 25M (GroupLens Research) · Wikidata (CC0)
          {m.wiki_url && <> · Özet: <a href={m.wiki_url} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>Wikipedia</a> (CC BY-SA 4.0)</>}
          {m.poster_credit && <> · Afiş: {m.poster_credit.artist ? `${m.poster_credit.artist}, ` : ''}{m.poster_credit.page
            ? <a href={m.poster_credit.page} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>Wikimedia Commons</a>
            : 'Wikimedia Commons'}{m.poster_credit.license && <> ({m.poster_credit.license_url
            ? <a href={m.poster_credit.license_url} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>{m.poster_credit.license}</a>
            : m.poster_credit.license})</>}</>}
          {m.imdb_id && <> · <a href={`https://www.imdb.com/title/${m.imdb_id}/`} target="_blank" rel="noopener noreferrer" style={{ textDecoration: 'underline' }}>IMDb</a></>}
        </p>
      </div>
      {listOpen && <AddToList movieId={m.id} onClose={() => setListOpen(false)} />}
    </div>
  )
}

function AddToList({ movieId, onClose }: { movieId: number; onClose: () => void }) {
  const toast = useToast()
  const lists = useAsync((s) => api<ListLite[]>('/me/lists', { signal: s }), [])
  const [name, setName] = useState('')
  const add = async (listId: number, listName: string) => {
    await api(`/me/lists/${listId}/items`, { method: 'POST', body: { movie_id: movieId } })
    toast(`“${listName}” listesine eklendi`)
    onClose()
  }
  const create = async () => {
    try {
      const l = await api<ListLite>('/me/lists', { method: 'POST', body: { name } })
      await add(l.id, l.name)
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }
  return (
    <Modal onClose={onClose} label="Listeye ekle">
      <div className="stack">
        <h2>Listeye ekle</h2>
        {lists.data?.map((l) => (
          <button key={l.id} className="btn" style={{ justifyContent: 'space-between' }} onClick={() => add(l.id, l.name)}>
            {l.name} <span className="faint">{l.count} film</span>
          </button>
        ))}
        {lists.data?.length === 0 && <p className="faint">Henüz listen yok.</p>}
        <hr className="divider" />
        <div className="row" style={{ flexWrap: 'nowrap' }}>
          <input className="input" placeholder="Yeni liste adı" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} aria-label="Yeni liste adı" />
          <button className="btn btn-primary" disabled={!name.trim()} onClick={create}>Oluştur</button>
        </div>
      </div>
    </Modal>
  )
}
