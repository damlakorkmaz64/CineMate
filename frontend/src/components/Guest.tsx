import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Me } from '../lib/api'
import { useAuth } from '../lib/auth'

/** "Kayıt olmadan dene": starts a temporary, sandboxed guest session (deleted after 24 h). */
export function GuestButton({ className = 'btn' }: { className?: string }) {
  const { setMe } = useAuth()
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const start = async () => {
    setBusy(true)
    setErr(null)
    try {
      const me = await api<Me>('/auth/guest', { method: 'POST' })
      setMe(me)
      nav('/onboarding', { replace: true })
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button type="button" className={className} onClick={start} disabled={busy}>{busy ? 'Hazırlanıyor…' : 'Kayıt olmadan dene'}</button>
      {err && <p className="error-text" role="alert">{err}</p>}
    </>
  )
}

export const GUEST_NOTE = 'Misafir oturumu 24 saat sonra tüm verileriyle silinir. Gerçek kullanıcılarla değil, yalnızca “Demo” etiketli profillerle eşleşirsin.'

/** Shown on every page while the visitor is a guest. */
export function GuestBanner() {
  const { me, logout } = useAuth()
  const nav = useNavigate()
  if (!me?.is_guest) return null
  return (
    <div className="guest-banner" role="note">
      <div className="container row">
        <span className="badge-demo">Misafir</span>
        <span>{GUEST_NOTE}</span>
        <button type="button" className="btn btn-sm" style={{ marginLeft: 'auto' }}
          onClick={async () => { await logout(); nav('/register') }}>Kalıcı hesap oluştur</button>
      </div>
    </div>
  )
}

export function GuestOnlyDemoNote() {
  const { me } = useAuth()
  if (!me?.is_guest) return null
  return <p className="faint" style={{ fontSize: '0.86rem' }}>Misafir modundasın: keşif destesinde yalnızca MovieLens'teki anonim izleyicilerin puanlarından oluşturulmuş <span className="badge-demo">Demo</span> profiller var. <Link to="/register" style={{ color: 'var(--amber)' }}>Gerçek kişilerle tanışmak için kayıt ol.</Link></p>
}
