import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { IHeart, IPeople, IX } from '../components/Icons'
import { Avatar, Empty, ErrorState, Modal, Poster, Spinner } from '../components/ui'
import { api, type FriendCard, type Me, type PublicUser } from '../lib/api'
import { useAuth } from '../lib/auth'
import { genreTr } from '../lib/format'
import { useTitle } from '../lib/hooks'
import { cardTransform, decide, stampOpacity, type Decision } from '../lib/swipe'
import { GuestOnlyDemoNote } from '../components/Guest'
import { useToast } from '../lib/toast'

type MatchInfo = { match_id: number; user: PublicUser; compatibility: number }

export default function Friends() {
  useTitle('Arkadaş bul')
  const { me, setMe } = useAuth()
  const toast = useToast()
  const [deck, setDeck] = useState<FriendCard[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [exhausted, setExhausted] = useState(false)
  const [match, setMatch] = useState<MatchInfo | null>(null)
  const seen = useRef(new Set<number>())

  const load = useCallback(async () => {
    setErr(null)
    try {
      const r = await api<{ cards: FriendCard[] }>('/discover?limit=12')
      const fresh = r.cards.filter((c) => !seen.current.has(c.user.id))
      fresh.forEach((c) => seen.current.add(c.user.id))
      setDeck((d) => [...d, ...fresh])
      if (!fresh.length) setExhausted(true)
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (me?.discover_enabled && me.can_match) load()
    else setLoading(false)
  }, [me?.discover_enabled, me?.can_match, load])

  const onDecide = async (card: FriendCard, d: Exclude<Decision, null>) => {
    setDeck((x) => x.filter((c) => c.user.id !== card.user.id))
    try {
      const r = await api<{ matched: boolean } & Partial<MatchInfo>>('/discover/swipe', { method: 'POST', body: { user_id: card.user.id, liked: d === 'like' } })
      if (r.matched && r.match_id && r.user) setMatch({ match_id: r.match_id, user: r.user, compatibility: r.compatibility ?? card.compatibility })
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  useEffect(() => {
    if (!loading && deck.length < 3 && !exhausted && me?.discover_enabled) load()
  }, [deck.length, loading, exhausted, me?.discover_enabled, load])

  const enable = async () => {
    try {
      setMe(await api<Me>('/me/privacy', { method: 'PATCH', body: { discover_enabled: true } }))
      setLoading(true)
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  if (!me) return null
  if (!me.can_match) {
    return (
      <div className="container page">
        <Empty title="Arkadaş keşfi 18 yaş ve üzeri içindir" icon={<IPeople />}>
          <p>Güvenliğin için bu özellik ilk sürümde yalnızca yetişkin kullanıcılara açık. Film günlüğün ve önerilerin tamamen kullanılabilir.</p>
          <Link className="btn btn-primary" to="/recommend">Önerilere git</Link>
        </Empty>
      </div>
    )
  }
  if (!me.discover_enabled) {
    return (
      <div className="container page" style={{ maxWidth: 760 }}>
        <div className="stack" style={{ ['--gap' as string]: '22px' }}>
          <span className="eyebrow">İsteğe bağlı</span>
          <h1>Aynı sahnelerde gülen,<br />aynı finallerde susan insanlar.</h1>
          <p className="muted" style={{ fontSize: '1.05rem' }}>
            CineMate, yalnızca aynı filmleri izlemiş olmanıza değil, onları <em>aynı şekilde</em> sevip sevmediğinize bakar. Bu bir flört uygulaması değil — sinema arkadaşlığı.
          </p>
          <div className="panel stack" style={{ ['--gap' as string]: '10px' }}>
            <h3>Açtığında diğer kullanıcılar şunları görür</h3>
            <p className="muted">✓ Görünen adın, kullanıcı adın, avatarın ve biyografin · ✓ Favori filmlerin ve türlerin · ✓ Ortak filmleriniz ve uyum yüzdesi</p>
            <h3 style={{ marginTop: 8 }}>Asla gösterilmez</h3>
            <p className="muted">✗ E-postan · ✗ Doğum tarihin veya yaşın · ✗ İzleme geçmişini gizlediysen ortak film listesi</p>
          </div>
          <div className="row"><button className="btn btn-primary" onClick={enable}>Arkadaş keşfini aç</button><Link to="/settings" className="btn btn-ghost">Gizlilik ayarları</Link></div>
        </div>
      </div>
    )
  }

  const top = deck[0]
  return (
    <div className="container page">
      <GuestOnlyDemoNote />
      <div className="deck-wrap">
        <div className="stack" style={{ ['--gap' as string]: '0px', alignItems: 'center' }}>
          <div className="deck" aria-live="polite">
            {loading && !deck.length && <div style={{ display: 'grid', placeItems: 'center', height: '100%' }}><Spinner /></div>}
            {err && <ErrorState message={err} onRetry={load} />}
            {!loading && !err && !deck.length && (
              <Empty title="Şimdilik bu kadar" icon={<IPeople />}>
                <p>Zevkine uyan herkese baktın. Daha fazla film puanladıkça yeni eşleşmeler ortaya çıkar.</p>
                <Link to="/matches" className="btn">Eşleşmelerim</Link>
              </Empty>
            )}
            {deck.slice(0, 3).reverse().map((c, i, arr) => {
              const depth = arr.length - 1 - i
              return <SwipeCard key={c.user.id} card={c} depth={depth} onDecide={(d) => onDecide(c, d)} />
            })}
          </div>
          {top && (
            <div className="deck-actions">
              <button className="round pass" aria-label={`${top.user.display_name} profilini geç`} onClick={() => document.dispatchEvent(new CustomEvent('deck', { detail: 'pass' }))}><IX /></button>
              <button className="round like" aria-label={`${top.user.display_name} ile arkadaş olmak istiyorum`} onClick={() => document.dispatchEvent(new CustomEvent('deck', { detail: 'like' }))}><IHeart /></button>
            </div>
          )}
          <p className="faint" style={{ fontSize: '0.78rem', marginTop: 14 }}>Klavye: <span className="kbd">←</span> geç · <span className="kbd">→</span> beğen · Mobilde kartı kaydır</p>
        </div>
        <aside className="deck-side stack" style={{ ['--gap' as string]: '18px' }}>
          <span className="eyebrow">Arkadaş keşfi</span>
          <h2>Zevkler buluşunca eşleşirsiniz.</h2>
          <p className="muted">İkiniz de birbirinizi beğenirseniz eşleşirsiniz; mesajlaşma ve ortak izleme listesi açılır. Geçtiğin kişiye bildirim gitmez.</p>
          {top && (
            <div className="panel stack" style={{ ['--gap' as string]: '10px' }}>
              <h3>Uyum neye dayanıyor?</h3>
              <p className="muted" style={{ fontSize: '0.9rem' }}>
                Ortak filmlere verdiğiniz puanların benzerliği, sevdiğiniz temalar, yönetmenler ve oyuncular, tür dağılımı ve popüler/az bilinen film iştahınız birlikte değerlendirilir.
                Az ortak verisi olan profillerde yüzde, yanıltıcı olmasın diye %50’ye yaklaştırılır.
              </p>
              <div className="faint" style={{ fontSize: '0.82rem' }}>Bu kart için güven: %{Math.round(top.confidence * 100)}</div>
            </div>
          )}
          <Link to="/matches" className="btn" style={{ alignSelf: 'flex-start' }}>Eşleşmelerim</Link>
        </aside>
      </div>
      {match && <MatchModal m={match} onClose={() => setMatch(null)} />}
    </div>
  )
}

function SwipeCard({ card, depth, onDecide }: { card: FriendCard; depth: number; onDecide: (d: 'like' | 'pass') => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const start = useRef<{ x: number; y: number; t: number } | null>(null)
  const [drag, setDrag] = useState({ dx: 0, dy: 0, active: false })
  const [gone, setGone] = useState<Decision>(null)

  const fling = useCallback((d: 'like' | 'pass') => {
    setGone(d)
    setTimeout(() => onDecide(d), 280)
  }, [onDecide])

  useEffect(() => {
    if (depth !== 0) return
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest('input,textarea')) return
      if (e.key === 'ArrowRight') fling('like')
      if (e.key === 'ArrowLeft') fling('pass')
    }
    const onBtn = (e: Event) => fling((e as CustomEvent).detail)
    window.addEventListener('keydown', onKey)
    document.addEventListener('deck', onBtn)
    return () => { window.removeEventListener('keydown', onKey); document.removeEventListener('deck', onBtn) }
  }, [depth, fling])

  const onDown = (e: React.PointerEvent) => {
    if (depth !== 0 || (e.target as HTMLElement).closest('a,button')) return
    start.current = { x: e.clientX, y: e.clientY, t: performance.now() }
    ref.current?.setPointerCapture(e.pointerId)
    setDrag({ dx: 0, dy: 0, active: true })
  }
  const onMove = (e: React.PointerEvent) => {
    if (!start.current) return
    setDrag({ dx: e.clientX - start.current.x, dy: e.clientY - start.current.y, active: true })
  }
  const onUp = (e: React.PointerEvent) => {
    if (!start.current) return
    const dt = Math.max(1, performance.now() - start.current.t)
    const dx = e.clientX - start.current.x
    start.current = null
    const d = decide(dx, dx / dt, ref.current?.offsetWidth)
    if (d) fling(d)
    setDrag({ dx: 0, dy: 0, active: false })
  }

  const style = gone
    ? { transform: `translate(${gone === 'like' ? 640 : -640}px, 40px) rotate(${gone === 'like' ? 24 : -24}deg)`, opacity: 0 }
    : depth === 0 ? { transform: cardTransform(drag.dx, drag.dy) } : undefined
  const fav = card.favorites
  const u = card.user

  return (
    <div ref={ref} className={`pcard ${drag.active ? 'dragging' : ''} ${depth === 1 ? 'behind' : depth === 2 ? 'behind2' : ''}`} style={style}
      onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
      aria-hidden={depth !== 0} aria-label={depth === 0 ? `${u.display_name}, %${card.compatibility} uyum` : undefined} role={depth === 0 ? 'group' : undefined}>
      <span className="stamp like" style={{ opacity: gone === 'like' ? 1 : drag.dx > 0 ? stampOpacity(drag.dx) : 0 }}>ARKADAŞ</span>
      <span className="stamp nope" style={{ opacity: gone === 'pass' ? 1 : drag.dx < 0 ? stampOpacity(drag.dx) : 0 }}>GEÇ</span>
      <div className="pcard-top">
        <div className="pcard-collage">{(fav.length ? fav : card.common_watched).slice(0, 4).map((m) => <div key={m.id}><Poster movie={m} /></div>)}</div>
        <div className="pcard-id">
          <Avatar name={u.display_name} avatar={u.avatar} size={64} />
          <div className="stack" style={{ ['--gap' as string]: '2px', minWidth: 0 }}>
            <div className="row" style={{ ['--gap' as string]: '8px' }}><h2 style={{ fontSize: '1.6rem' }}>{u.display_name}</h2>{u.is_demo && <span className="badge-demo" title="MovieLens'teki gerçek ve anonim bir izleyicinin puanlarından oluşturulmuş demo profil">Demo</span>}</div>
            <span className="faint" style={{ fontSize: '0.85rem' }}>@{u.username}</span>
          </div>
          <div className="compat"><div className="pct">%{card.compatibility}</div><div className="lbl">Sinema uyumu</div></div>
        </div>
      </div>
      <div className="pcard-body">
        {u.bio && <p style={{ fontSize: '0.95rem' }}>{u.bio}</p>}
        <div>
          <h4>Neden eşleştiniz?</h4>
          <ul className="reasons" style={{ listStyle: 'none', margin: 0, padding: 0 }}>{card.reasons.map((r) => <li key={r} className="reason" style={{ fontSize: '0.86rem' }}>{r}</li>)}</ul>
        </div>
        {u.fav_genres.length > 0 && <div><h4>Favori türler</h4><div className="row" style={{ ['--gap' as string]: '6px' }}>{u.fav_genres.map((g) => <span key={g} className="tag">{genreTr(g)}</span>)}</div></div>}
        {fav.length > 0 && <div><h4>Favori filmleri</h4><div className="mini-posters">{fav.map((m) => <Poster key={m.id} movie={m} />)}</div></div>}
        {card.common_favorites.length > 0 && <div><h4>Ortak favoriler</h4><p style={{ fontSize: '0.9rem' }}>{card.common_favorites.map((m) => m.title).join(' · ')}</p></div>}
        <div>
          <h4>Ortak izlenen · {card.common_watched_count}</h4>
          {card.history_hidden ? <p className="faint" style={{ fontSize: '0.85rem' }}>Bu kullanıcı izleme geçmişini gizliyor.</p>
            : card.common_watched.length ? <p className="muted" style={{ fontSize: '0.88rem' }}>{card.common_watched.map((m) => m.title).join(' · ')}</p>
              : <p className="faint" style={{ fontSize: '0.85rem' }}>Henüz ortak film yok — uyum, sevdiğiniz temalara dayanıyor.</p>}
        </div>
        {card.top_themes.length > 0 && <div><h4>Sevdiği temalar</h4><div className="row" style={{ ['--gap' as string]: '6px' }}>{card.top_themes.map((t) => <span key={t} className="tag">{t}</span>)}</div></div>}
      </div>
    </div>
  )
}

function MatchModal({ m, onClose }: { m: MatchInfo; onClose: () => void }) {
  const nav = useNavigate()
  const { me } = useAuth()
  return (
    <Modal onClose={onClose} label="Yeni eşleşme">
      <div className="stack" style={{ alignItems: 'center', textAlign: 'center', ['--gap' as string]: '18px' }}>
        <span className="eyebrow">Eşleştiniz</span>
        <div className="row" style={{ ['--gap' as string]: '0px' }}>
          {me && <Avatar name={me.display_name} avatar={me.avatar} size={84} />}
          <div style={{ marginLeft: -16 }}><Avatar name={m.user.display_name} avatar={m.user.avatar} size={84} /></div>
        </div>
        <h2>Sen ve {m.user.display_name}</h2>
        <p className="muted">%{Math.round(m.compatibility)} sinema uyumu. İlk mesajı at ya da birlikte izleyebileceğiniz filmlere göz atın.</p>
        <div className="row" style={{ justifyContent: 'center' }}>
          <button className="btn btn-primary" onClick={() => nav(`/messages/${m.match_id}`)}>Mesaj gönder</button>
          <button className="btn" onClick={() => nav(`/matches/${m.match_id}`)}>Birlikte ne izlesek?</button>
        </div>
        <button className="btn btn-ghost btn-sm" onClick={onClose}>Keşfe devam et</button>
      </div>
    </Modal>
  )
}
