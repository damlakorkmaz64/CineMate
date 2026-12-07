import { useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, type Me } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useTitle } from '../lib/hooks'
import { GuestButton } from '../components/Guest'
import { PosterWall, usePosterWall } from './Landing'

function Art({ quote }: { quote: string }) {
  const wall = usePosterWall()
  return (
    <div className="auth-art">
      {wall.data && <PosterWall movies={wall.data} />}
      <p className="auth-quote">{quote}</p>
    </div>
  )
}

export function Login() {
  useTitle('Giriş yap')
  const { setMe } = useAuth()
  const nav = useNavigate()
  const loc = useLocation() as { state?: { from?: string } }
  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      const me = await api<Me>('/auth/login', { method: 'POST', body: { login, password } })
      setMe(me)
      nav(me.onboarded ? loc.state?.from ?? '/home' : '/onboarding', { replace: true })
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth">
      <Art quote="“Sinema, hayatın sıkıcı kısımları kesilmiş hâlidir.”" />
      <div className="auth-form">
        <form onSubmit={submit} className="stack" style={{ ['--gap' as string]: '18px' }} noValidate>
          <div className="stack" style={{ ['--gap' as string]: '8px' }}>
            <span className="eyebrow">Tekrar hoş geldin</span>
            <h1 style={{ fontSize: '2.2rem' }}>Perde açılıyor</h1>
          </div>
          <div className="field">
            <label htmlFor="login">E-posta veya kullanıcı adı</label>
            <input id="login" className="input" autoComplete="username" value={login} onChange={(e) => setLogin(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="password">Şifre</label>
            <input id="password" type="password" className="input" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </div>
          {err && <p className="error-text" role="alert">{err}</p>}
          <button className="btn btn-primary" disabled={busy || !login || !password}>{busy ? 'Giriş yapılıyor…' : 'Giriş yap'}</button>
          <p className="muted" style={{ fontSize: '0.9rem' }}>Hesabın yok mu? <Link to="/register" style={{ color: 'var(--amber)' }}>Kayıt ol</Link> ya da</p>
          <GuestButton className="btn btn-ghost" />
        </form>
      </div>
    </div>
  )
}

export function Register() {
  useTitle('Kayıt ol')
  const { setMe } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ display_name: '', username: '', email: '', password: '', birth_date: '' })
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value })
  const pwOk = /^(?=.*[A-Za-z])(?=.*\d).{8,}$/.test(f.password)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr(null)
    try {
      const me = await api<Me>('/auth/register', { method: 'POST', body: f })
      setMe(me)
      nav('/onboarding', { replace: true })
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth">
      <Art quote="Zevkine göre filmler, zevkini paylaşan insanlar." />
      <div className="auth-form">
        <form onSubmit={submit} className="stack" style={{ ['--gap' as string]: '16px' }} noValidate>
          <div className="stack" style={{ ['--gap' as string]: '8px' }}>
            <span className="eyebrow">Ücretsiz · Reklamsız</span>
            <h1 style={{ fontSize: '2.2rem' }}>Koltuğunu ayırt</h1>
          </div>
          <div className="field">
            <label htmlFor="display_name">Adın</label>
            <input id="display_name" className="input" autoComplete="given-name" maxLength={60} value={f.display_name} onChange={set('display_name')} required />
          </div>
          <div className="field">
            <label htmlFor="username">Kullanıcı adı</label>
            <input id="username" className="input" autoComplete="username" maxLength={30} pattern="[A-Za-z0-9_.]{3,30}" value={f.username} onChange={set('username')} required />
            <span className="hint">3-30 karakter: harf, rakam, _ ve .</span>
          </div>
          <div className="field">
            <label htmlFor="email">E-posta</label>
            <input id="email" type="email" className="input" autoComplete="email" value={f.email} onChange={set('email')} required />
          </div>
          <div className="field">
            <label htmlFor="pw">Şifre</label>
            <input id="pw" type="password" className="input" autoComplete="new-password" value={f.password} onChange={set('password')} required aria-describedby="pw-hint" />
            <span id="pw-hint" className="hint" style={{ color: f.password && !pwOk ? '#ff9a88' : undefined }}>En az 8 karakter, harf ve rakam içermeli</span>
          </div>
          <div className="field">
            <label htmlFor="bd">Doğum tarihi</label>
            <input id="bd" type="date" className="input" value={f.birth_date} onChange={set('birth_date')} required max={new Date().toISOString().slice(0, 10)} />
            <span className="hint">Yaşın kimseye gösterilmez. Arkadaş keşfi yalnızca 18 yaş ve üzeri içindir.</span>
          </div>
          {err && <p className="error-text" role="alert">{err}</p>}
          <button className="btn btn-primary" disabled={busy || !pwOk || !f.email || !f.username || !f.display_name || !f.birth_date}>
            {busy ? 'Oluşturuluyor…' : 'Hesap oluştur'}
          </button>
          <p className="muted" style={{ fontSize: '0.9rem' }}>Zaten üye misin? <Link to="/login" style={{ color: 'var(--amber)' }}>Giriş yap</Link></p>
        </form>
      </div>
    </div>
  )
}
