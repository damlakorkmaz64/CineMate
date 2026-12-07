import { useEffect } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { useRealtime } from '../lib/realtime'
import { IChat, IHome, IPeople, ISpark, IUser, Logo } from './Icons'
import { Avatar } from './ui'

const LINKS = [
  { to: '/home', label: 'Ana Sayfa', icon: IHome },
  { to: '/recommend', label: 'Öneriler', icon: ISpark },
  { to: '/discover', label: 'Keşfet' },
  { to: '/friends', label: 'Arkadaş Bul', icon: IPeople },
  { to: '/messages', label: 'Mesajlar', icon: IChat },
  { to: '/diary', label: 'Günlüğüm' },
]

export default function Shell() {
  const { me } = useAuth()
  const { unread } = useRealtime()
  const loc = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [loc.pathname])
  const tabs = [LINKS[0], LINKS[1], LINKS[3], LINKS[4], { to: '/profile', label: 'Profil', icon: IUser }]
  return (
    <>
      <a href="#main" className="sr-only">İçeriğe geç</a>
      <header className="nav">
        <div className="container">
          <Link to={me ? '/home' : '/'} className="logo" aria-label="CineMate ana sayfa"><Logo />CineMate</Link>
          {me && (
            <nav className="nav-links" aria-label="Ana menü">
              {LINKS.map((l) => (
                <NavLink key={l.to} to={l.to} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                  {l.label}
                  {l.to === '/messages' && unread > 0 && <span className="dot" aria-label={`${unread} okunmamış`}>{unread}</span>}
                </NavLink>
              ))}
            </nav>
          )}
          <div className="row" style={{ marginLeft: 'auto' }}>
            {me ? (
              <Link to="/profile" aria-label="Profilim" className="row" style={{ ['--gap' as string]: '10px' }}>
                <Avatar name={me.display_name} avatar={me.avatar} size={36} />
              </Link>
            ) : loc.pathname !== '/login' && loc.pathname !== '/register' ? (
              <>
                <Link to="/login" className="btn btn-ghost btn-sm">Giriş yap</Link>
                <Link to="/register" className="btn btn-primary btn-sm">Ücretsiz katıl</Link>
              </>
            ) : null}
          </div>
        </div>
      </header>
      <main id="main"><Outlet /></main>
      {me && (
        <nav className="tabbar" aria-label="Alt menü">
          {tabs.map((t) => {
            const Icon = t.icon!
            return (
              <NavLink key={t.to} to={t.to} className={({ isActive }) => `tab ${isActive ? 'active' : ''}`}>
                <Icon />
                {t.label}
                {t.to === '/messages' && unread > 0 && <span className="dot">{unread}</span>}
              </NavLink>
            )
          })}
        </nav>
      )}
    </>
  )
}
