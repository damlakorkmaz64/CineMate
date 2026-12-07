import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { IBan, IFlag, IPlus, ISpark } from '../components/Icons'
import { Avatar, Empty, ErrorState, Modal, MovieCard, Reasons, SkeletonGrid } from '../components/ui'
import { api, type FriendCard, type MovieCard as MC, type PublicUser, type RecItem } from '../lib/api'
import { genreTr } from '../lib/format'
import { useAsync, useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'

type Shared = MC & { added_by_me: boolean; watched: boolean }

export default function MatchDetail() {
  const { id } = useParams()
  const nav = useNavigate()
  const toast = useToast()
  const [q, setQ] = useState('')
  const [query, setQuery] = useState('')
  const [report, setReport] = useState(false)
  const info = useAsync((s) => api<FriendCard & { id: number }>(`/matches/${id}`, { signal: s }), [id])
  const joint = useAsync((s) => api<{ items: RecItem[]; partner: PublicUser }>(`/matches/${id}/joint${query ? `?q=${encodeURIComponent(query)}` : ''}`, { signal: s }), [id, query])
  const shared = useAsync((s) => api<Shared[]>(`/matches/${id}/watchlist`, { signal: s }), [id])
  useTitle(info.data ? `${info.data.user.display_name} ile` : 'Eşleşme')

  const add = async (m: MC) => {
    await api(`/matches/${id}/watchlist`, { method: 'POST', body: { movie_id: m.id } })
    toast(`“${m.title}” ortak listenize eklendi`)
    shared.reload()
  }
  const toggleWatched = async (m: Shared) => { await api(`/matches/${id}/watchlist/${m.id}`, { method: 'PATCH' }); shared.reload() }
  const remove = async (m: Shared) => { await api(`/matches/${id}/watchlist/${m.id}`, { method: 'DELETE' }); shared.reload() }
  const unmatch = async () => {
    if (!confirm('Eşleşmeyi kaldırmak istediğine emin misin? Mesajlaşma kapanır.')) return
    await api(`/matches/${id}`, { method: 'DELETE' })
    toast('Eşleşme kaldırıldı')
    nav('/matches')
  }
  const block = async () => {
    if (!info.data || !confirm(`${info.data.user.display_name} engellensin mi? Seni bir daha göremez ve sana yazamaz.`)) return
    await api(`/users/${info.data.user.id}/block`, { method: 'POST' })
    toast('Kullanıcı engellendi')
    nav('/matches')
  }

  if (info.error) return <div className="container page"><ErrorState message={info.error} /></div>
  const u = info.data?.user

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '40px' }}>
      {info.data && u && (
        <section className="profile-head">
          <Avatar name={u.display_name} avatar={u.avatar} size={96} />
          <div className="stack" style={{ ['--gap' as string]: '8px', flex: 1, minWidth: 240 }}>
            <div className="row" style={{ ['--gap' as string]: '10px' }}><h1 style={{ fontSize: '2.4rem' }}>{u.display_name}</h1>{u.is_demo && <span className="badge-demo">Demo</span>}</div>
            <span className="faint">@{u.username} · %{info.data.compatibility} sinema uyumu</span>
            {u.bio && <p className="muted">{u.bio}</p>}
            <div className="row" style={{ ['--gap' as string]: '6px' }}>{u.fav_genres.map((g) => <span key={g} className="tag">{genreTr(g)}</span>)}</div>
          </div>
          <div className="row">
            <Link to={`/messages/${id}`} className="btn btn-primary">Mesaj</Link>
            <Link to={`/u/${u.username}`} className="btn">Profil</Link>
          </div>
        </section>
      )}

      <section className="stack" style={{ ['--gap' as string]: '18px' }}>
        <div className="stack" style={{ ['--gap' as string]: '6px' }}>
          <span className="eyebrow">Ortak film önerisi</span>
          <h2>İkinizin de seveceği, ikinizin de izlemediği filmler</h2>
          <p className="muted">Biri diğerinin zevkini bastırmasın diye her film iki kişi için ayrı ayrı puanlanır; birinin hiç sevmeyeceği filmler elenir.</p>
        </div>
        <form className="ask" style={{ maxWidth: 640 }} onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()) }}>
          <span className="lead"><ISpark /></span>
          <input className="ask-input" style={{ height: 52 }} placeholder="İsteğe bağlı: örn. hafif bir komedi" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Ortak öneri isteği" maxLength={300} />
          <button className="btn btn-primary go" style={{ height: 36, top: 8 }}><span>Bul</span></button>
        </form>
        {joint.error && <ErrorState message={joint.error} onRetry={joint.reload} />}
        {joint.loading && !joint.data ? <SkeletonGrid cls="reco-grid" n={6} /> : joint.data?.items.length === 0 ? <Empty title="Ortak öneri bulunamadı"><p>İsteği gevşetmeyi dene.</p></Empty> : (
          <div className="reco-grid">
            {joint.data?.items.map((m) => (
              <MovieCard key={m.id} movie={m}>
                {m.fit && <div className="faint" style={{ fontSize: '0.75rem' }}>{Object.entries(m.fit).map(([k, v]) => `${k}: %${v}`).join(' · ')}</div>}
                <Reasons reasons={m.reasons} />
                <button className="btn btn-sm" onClick={() => add(m)}><IPlus width={15} height={15} /> Ortak listeye</button>
              </MovieCard>
            ))}
          </div>
        )}
      </section>

      <section className="stack" style={{ ['--gap' as string]: '14px' }}>
        <h2>Ortak izleme listeniz</h2>
        {shared.data?.length === 0 && <p className="faint">Henüz boş. Yukarıdaki önerilerden ya da mesajlarda paylaştığınız filmlerden ekleyin.</p>}
        <div className="grid">
          {shared.data?.map((m) => (
            <MovieCard key={m.id} movie={m}>
              <span className="faint" style={{ fontSize: '0.75rem' }}>{m.added_by_me ? 'Sen ekledin' : `${u?.display_name ?? ''} ekledi`}{m.watched ? ' · izlendi ✓' : ''}</span>
              <div className="row" style={{ ['--gap' as string]: '6px' }}>
                <button className={`btn btn-sm ${m.watched ? 'is-on' : ''}`} onClick={() => toggleWatched(m)}>{m.watched ? 'İzlendi' : 'İzledik'}</button>
                <button className="btn btn-sm btn-ghost" aria-label="Listeden çıkar" onClick={() => remove(m)}>×</button>
              </div>
            </MovieCard>
          ))}
        </div>
      </section>

      <section className="row" style={{ borderTop: '1px solid var(--line)', paddingTop: 24 }}>
        <button className="btn btn-sm btn-ghost" onClick={unmatch}>Eşleşmeyi kaldır</button>
        <button className="btn btn-sm btn-danger" onClick={block}><IBan width={15} height={15} /> Engelle</button>
        <button className="btn btn-sm btn-ghost" onClick={() => setReport(true)}><IFlag width={15} height={15} /> Şikâyet et</button>
      </section>
      {report && u && <ReportModal userId={u.id} name={u.display_name} onClose={() => setReport(false)} />}
    </div>
  )
}

export function ReportModal({ userId, name, onClose }: { userId: number; name: string; onClose: () => void }) {
  const toast = useToast()
  const [reason, setReason] = useState('harassment')
  const [details, setDetails] = useState('')
  const send = async () => {
    try {
      const r = await api<{ message: string }>('/reports', { method: 'POST', body: { user_id: userId, reason, details } })
      toast(r.message)
      onClose()
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }
  return (
    <Modal onClose={onClose} label="Şikâyet et">
      <div className="stack">
        <h2>{name} kullanıcısını şikâyet et</h2>
        <div className="field">
          <label htmlFor="reason">Neden</label>
          <select id="reason" className="select" value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="harassment">Taciz veya zorbalık</option><option value="spam">Spam</option><option value="inappropriate">Uygunsuz içerik</option>
            <option value="fake">Sahte profil</option><option value="underage">18 yaşından küçük olabilir</option><option value="other">Diğer</option>
          </select>
        </div>
        <div className="field"><label htmlFor="det">Ayrıntılar (isteğe bağlı)</label><textarea id="det" className="textarea" maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} /></div>
        <div className="row"><button className="btn btn-primary" onClick={send}>Gönder</button><button className="btn btn-ghost" onClick={onClose}>Vazgeç</button></div>
      </div>
    </Modal>
  )
}
