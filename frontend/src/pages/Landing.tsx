import { Link } from 'react-router-dom'
import { GuestButton } from '../components/Guest'
import { Poster } from '../components/ui'
import { api, type MovieCard } from '../lib/api'
import { useAsync, useTitle } from '../lib/hooks'

export function PosterWall({ movies }: { movies: MovieCard[] }) {
  const withPosters = movies.filter((m) => m.poster_url)
  const src = withPosters.length >= 16 ? withPosters : movies
  const cols = Array.from({ length: 8 }, (_, c) => src.filter((_, i) => i % 8 === c))
  return (
    <div className="hero-wall" aria-hidden>
      {cols.map((col, i) => (
        <div className="col" key={i}>
          {[...col, ...col].map((m, j) => <Poster key={`${m.id}-${j}`} movie={m} />)}
        </div>
      ))}
    </div>
  )
}

export function usePosterWall() {
  return useAsync((s) => api<{ items: MovieCard[] }>('/movies/search?sort=popular&size=60', { signal: s }).then((r) => r.items), [])
}

export default function Landing() {
  useTitle('')
  const wall = usePosterWall()
  return (
    <>
      <section className="hero">
        {wall.data && <PosterWall movies={wall.data} />}
        <div className="container hero-content">
          <span className="eyebrow">Film günlüğü · Akıllı öneriler · Sinefil dostluklar</span>
          <h1>
            Bu akşam ne izlesek?<br />
            <em>Kiminle</em> izlesek?
          </h1>
          <p className="muted" style={{ fontSize: '1.1rem', maxWidth: 520 }}>
            Ne izlemek istediğini kendi cümlelerinle anlat; CineMate zevkini öğrensin, sana uygun filmleri ve aynı filmlere
            bayılan yeni arkadaşları bulsun.
          </p>
          <div className="row">
            <Link to="/register" className="btn btn-primary">Ücretsiz hesap oluştur</Link>
            <GuestButton />
            <Link to="/login" className="btn btn-ghost">Giriş yap</Link>
          </div>
          <p className="faint" style={{ fontSize: '0.8rem' }}>“Kayıt olmadan dene” geçici bir misafir oturumu açar: 24 saat sonra silinir ve yalnızca <span className="badge-demo">Demo</span> profillerle eşleşir.</p>
          <p className="faint" style={{ fontSize: '0.8rem' }}>
            “Sonunda ters köşe yapan psikolojik bir gerilim” · “Interstellar gibi ama daha az bilinen” · “Bugün üzgünüm, neşelendir beni”
          </p>
        </div>
      </section>
      <section className="container" style={{ padding: '80px 0 120px' }}>
        <div className="feature-grid">
          <div className="feature stack">
            <span className="num">01</span>
            <h3>Cümleyle ara, filmle bul</h3>
            <p className="muted">Doğal dilde isteğini yaz. Süre, dönem, tür ve tema filtrelerini anlayan hibrit öneri motoru, her önerinin nedenini açıkça söyler.</p>
          </div>
          <div className="feature stack">
            <span className="num">02</span>
            <h3>Zevkini öğrenen günlük</h3>
            <p className="muted">İzlediklerini kaydet, puanla, yorum yaz, listeler oluştur. Her puan önerilerini anında kişiselleştirir.</p>
          </div>
          <div className="feature stack">
            <span className="num">03</span>
            <h3>Sinefil arkadaşlar</h3>
            <p className="muted">Sadece aynı filmleri izlemiş olanları değil, onları seninle aynı şekilde sevenleri bul. Eşleş, mesajlaş, birlikte izleyecek film seç.</p>
          </div>
        </div>
      </section>
    </>
  )
}
