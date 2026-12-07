import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { IFlag, IGear } from '../components/Icons'
import { Avatar, Empty, ErrorState, MovieCard, Rail, Spinner } from '../components/ui'
import { api, type MovieCard as MC, type PublicUser, type Stats } from '../lib/api'
import { useAuth } from '../lib/auth'
import { genreTr, langTr } from '../lib/format'
import { useAsync, useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'
import { ReportModal } from './MatchDetail'

type ProfileT = PublicUser & {
  is_self: boolean; is_match: boolean; private: boolean; favorites?: MC[]; history_hidden?: boolean; stats?: Stats; recent?: MC[]
  lists?: { id: number; name: string; count: number }[]; compatibility?: number
}

export default function Profile() {
  const { username } = useParams()
  const { me, logout } = useAuth()
  const toast = useToast()
  const name = username ?? me?.username
  const p = useAsync((s) => api<ProfileT>(`/users/${name}`, { signal: s }), [name])
  const [report, setReport] = useState(false)
  useTitle(p.data?.display_name ?? 'Profil')

  if (p.error) return <div className="container page"><ErrorState message={p.error} /></div>
  if (!p.data) return <div className="container page"><Spinner /></div>
  const u = p.data
  const block = async () => {
    if (!confirm(`${u.display_name} engellensin mi?`)) return
    await api(`/users/${u.id}/block`, { method: 'POST' })
    toast('Kullanıcı engellendi')
    p.reload()
  }

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '44px' }}>
      <section className="profile-head">
        <Avatar name={u.display_name} avatar={u.avatar} size={112} />
        <div className="stack" style={{ ['--gap' as string]: '8px', flex: 1, minWidth: 240 }}>
          <div className="row" style={{ ['--gap' as string]: '10px' }}><h1>{u.display_name}</h1>{u.is_demo && <span className="badge-demo">Demo</span>}</div>
          <span className="faint">@{u.username}{u.compatibility !== undefined ? ` · %${u.compatibility} sinema uyumu` : ''}</span>
          {u.bio && <p className="muted" style={{ maxWidth: 560 }}>{u.bio}</p>}
          {u.fav_genres.length > 0 && <div className="row" style={{ ['--gap' as string]: '6px' }}>{u.fav_genres.map((g) => <span key={g} className="tag">{genreTr(g)}</span>)}</div>}
        </div>
        {u.is_self ? (
          <div className="row">
            <Link to="/settings" className="btn"><IGear /> Ayarlar</Link>
            <button className="btn btn-ghost" onClick={logout}>Çıkış yap</button>
          </div>
        ) : me && (
          <div className="row">
            <button className="btn btn-sm btn-ghost" onClick={() => setReport(true)}><IFlag width={15} height={15} /> Şikâyet</button>
            <button className="btn btn-sm btn-danger" onClick={block}>Engelle</button>
          </div>
        )}
      </section>

      {u.private && !u.is_self && !u.is_match ? (
        <Empty title="Bu profil gizli"><p>{u.display_name} profilini yalnızca eşleştiği kişilere gösteriyor.</p></Empty>
      ) : (
        <>
          {u.stats && <StatsView s={u.stats} />}
          {u.favorites && u.favorites.length > 0 && <Rail title="Favori filmler">{u.favorites.map((m) => <MovieCard key={m.id} movie={m} />)}</Rail>}
          {u.recent && u.recent.length > 0 && <Rail title="Son izlenenler">{u.recent.map((m) => <MovieCard key={m.id} movie={m} />)}</Rail>}
          {u.history_hidden && <p className="faint">{u.display_name} izleme geçmişini gizliyor.</p>}
          {u.lists && u.lists.length > 0 && (
            <section className="stack"><h2>Listeler</h2><div className="row">{u.lists.map((l) => <span key={l.id} className="chip static">{l.name} · {l.count}</span>)}</div></section>
          )}
          {u.is_self && u.stats?.watched === 0 && <Empty title="Profilin henüz boş"><p>Film puanladıkça zevk istatistiklerin burada belirir.</p><Link to="/discover" className="btn btn-primary">Film keşfet</Link></Empty>}
        </>
      )}
      {report && <ReportModal userId={u.id} name={u.display_name} onClose={() => setReport(false)} />}
    </div>
  )
}

function Bars({ data, label }: { data: [string, number][]; label?: (k: string) => string }) {
  const max = Math.max(1, ...data.map(([, v]) => v))
  return (
    <div className="bars">
      {data.map(([k, v]) => (
        <div className="bar" key={k}>
          <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={label ? label(k) : k}>{label ? label(k) : k}</span>
          <div className="track"><div className="fill" style={{ width: `${(v / max) * 100}%` }} /></div>
          <span className="faint" style={{ textAlign: 'right' }}>{v}</span>
        </div>
      ))}
    </div>
  )
}

function StatsView({ s }: { s: Stats }) {
  if (!s.watched) return null
  return (
    <section className="stack" style={{ ['--gap' as string]: '24px' }}>
      <div className="statline">
        <div><div className="n">{s.watched}</div><div className="l">Film</div></div>
        <div><div className="n">{s.hours}</div><div className="l">Saat</div></div>
        <div><div className="n">{s.avg_rating ?? '–'}</div><div className="l">Ortalama puan</div></div>
        <div><div className="n">{s.favorites}</div><div className="l">Favori</div></div>
      </div>
      <div className="cols">
        <div className="panel stack"><h3>En sevdiği türler</h3><Bars data={s.top_genres.slice(0, 6)} label={genreTr} /></div>
        <div className="panel stack"><h3>On yıllar</h3><Bars data={s.decades.slice(-7)} label={(d) => `${d}'ler`} /></div>
        <div className="panel stack"><h3>Puan dağılımı</h3><Bars data={s.rating_distribution} label={(r) => `${'★'.repeat(Math.floor(Number(r)))}${Number(r) % 1 ? '½' : ''}`} /></div>
        {s.top_directors.length > 0 && <div className="panel stack"><h3>Yönetmenler</h3><Bars data={s.top_directors} /></div>}
        {s.top_actors.length > 0 && <div className="panel stack"><h3>Oyuncular</h3><Bars data={s.top_actors} /></div>}
        {s.languages.length > 0 && <div className="panel stack"><h3>Diller</h3><Bars data={s.languages} label={langTr} /></div>}
      </div>
    </section>
  )
}
