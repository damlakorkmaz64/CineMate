import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ISpark } from '../components/Icons'
import { Empty, ErrorState, MovieCard, Rail, Reasons, SkeletonGrid } from '../components/ui'
import { api, type RecItem } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useAsync, useTitle } from '../lib/hooks'

type HomeData = { rows: { key: string; title: string; items: RecItem[] }[]; profile_size: number }

const greet = () => {
  const h = new Date().getHours()
  return h < 6 ? 'Gece seansı' : h < 12 ? 'Günaydın' : h < 18 ? 'İyi günler' : 'İyi akşamlar'
}

export default function Home() {
  useTitle('Ana Sayfa')
  const { me } = useAuth()
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const data = useAsync((s) => api<HomeData>('/recommendations/home', { signal: s }), [])

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '44px' }}>
      <section className="stack" style={{ ['--gap' as string]: '18px', maxWidth: 820 }}>
        <span className="eyebrow">{greet()}, {me?.display_name}</span>
        <h1>Bu akşam ne izlemek istersin?</h1>
        <form className="ask" onSubmit={(e) => { e.preventDefault(); nav(`/recommend?q=${encodeURIComponent(q)}`) }}>
          <span className="lead"><ISpark /></span>
          <input className="ask-input" placeholder="Örn. iki saatten kısa, eğlenceli bir bilim kurgu…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Ne izlemek istediğini yaz" />
          <button className="btn btn-primary go" disabled={!q.trim()}><span>Öner</span><ISpark /></button>
        </form>
      </section>

      {data.error && <ErrorState message={data.error} onRetry={data.reload} />}
      {data.loading && !data.data && <SkeletonGrid n={6} />}
      {data.data && data.data.profile_size < 10 && (
        <div className="panel spread">
          <div>
            <h3>Önerilerin daha da iyi olabilir</h3>
            <p className="muted">Şu an {data.data.profile_size} film biliyoruz. İzlediklerini puanladıkça öneriler ve arkadaş eşleşmeleri keskinleşir.</p>
          </div>
          <Link to="/discover" className="btn">Film puanla</Link>
        </div>
      )}
      {data.data?.rows.map((row) => (
        <Rail key={row.key} title={row.title} action={row.key === 'for_you' ? <Link to="/recommend" className="btn btn-sm">Tümü</Link> : undefined}>
          {row.items.map((m) => (
            <MovieCard key={m.id} movie={m} match={m.match}>
              {m.reasons && <Reasons reasons={m.reasons.slice(0, 2)} />}
              {m.similarity !== undefined && <span className="faint" style={{ fontSize: '0.75rem' }}>%{m.similarity} tematik benzerlik</span>}
            </MovieCard>
          ))}
        </Rail>
      ))}
      {data.data && data.data.rows.every((r) => !r.items.length) && (
        <Empty title="Henüz öneri yok">
          <p>Birkaç film puanla, sana özel öneriler burada belirsin.</p>
          <Link to="/discover" className="btn btn-primary">Filmleri keşfet</Link>
        </Empty>
      )}
      {me && !me.discover_enabled && me.can_match && (
        <section className="panel spread" style={{ background: 'linear-gradient(120deg, rgba(240,181,74,0.12), rgba(228,85,63,0.06))' }}>
          <div className="stack" style={{ ['--gap' as string]: '6px' }}>
            <span className="eyebrow">Yeni</span>
            <h2>Aynı filmlere bayılan insanlar seni bekliyor</h2>
            <p className="muted">Arkadaş keşfi isteğe bağlıdır. Açtığında yalnızca kullanıcı adın, biyografin ve favori filmlerin görünür.</p>
          </div>
          <Link to="/friends" className="btn btn-primary">Arkadaş keşfini aç</Link>
        </section>
      )}
    </div>
  )
}
