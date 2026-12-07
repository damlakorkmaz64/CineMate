import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { MovieCard as MC, Reason } from '../lib/api'
import { AVATARS, genreTr, hueFor } from '../lib/format'
import { IFilm } from './Icons'

export function Poster({ movie, eager, className = '' }: { movie: Pick<MC, 'title' | 'year' | 'poster_url'>; eager?: boolean; className?: string }) {
  const [failed, setFailed] = useState(false)
  const h = hueFor(movie.title)
  const show = movie.poster_url && !failed
  return (
    <div className={`poster ${className}`}>
      {!show && (
        <div className="poster-fallback" aria-hidden style={{ background: `linear-gradient(160deg, hsl(${h} 38% 26%), hsl(${(h + 40) % 360} 45% 11%))` }}>
          <div className="t">{movie.title}</div>
          {movie.year && <div className="y">{movie.year}</div>}
        </div>
      )}
      {show && (
        <img src={movie.poster_url!} alt={`${movie.title} afişi`} loading={eager ? 'eager' : 'lazy'} decoding="async"
          referrerPolicy="no-referrer" onError={() => setFailed(true)} />
      )}
    </div>
  )
}

export function MovieCard({ movie, children, match }: { movie: MC; children?: ReactNode; match?: number }) {
  return (
    <article className="mcard">
      <Link to={`/movie/${movie.id}`} aria-label={`${movie.title}${movie.year ? ` (${movie.year})` : ''}`} style={{ position: 'relative' }}>
        {match !== undefined && <span className="match-pill">%{match} uyum</span>}
        <Poster movie={movie} />
      </Link>
      <div className="meta">
        <Link to={`/movie/${movie.id}`} className="title" title={movie.title} style={{ display: 'block' }}>{movie.title}</Link>
        <div className="sub">
          {[movie.year, movie.genres?.slice(0, 2).map(genreTr).join(' · ')].filter(Boolean).join(' — ')}
        </div>
      </div>
      {children}
    </article>
  )
}

export function Reasons({ reasons }: { reasons: Reason[] }) {
  return (
    <ul className="reasons" aria-label="Neden önerildi" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
      {reasons.map((r, i) => <li key={i} className="reason">{r.text}</li>)}
    </ul>
  )
}

export function Rail({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <section className="rail stack" style={{ ['--gap' as string]: '14px' }}>
      <div className="spread"><h2>{title}</h2>{action}</div>
      <div className="rail-track">{children}</div>
    </section>
  )
}

export function Avatar({ name, avatar, size = 44 }: { name: string; avatar: string; size?: number }) {
  const [a, b] = AVATARS[avatar] ?? AVATARS['reel-1']
  return (
    <span className="avatar" aria-hidden style={{ width: size, height: size, fontSize: size * 0.42, background: `linear-gradient(140deg, ${a}, ${b})` }}>
      {name.trim().charAt(0).toLocaleUpperCase('tr-TR')}
    </span>
  )
}

const STAR = 'M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4L2.8 9.5l6.4-.8z'

export function Stars({ value, onChange, size = 'md', label = 'Puan' }: { value: number | null; onChange?: (v: number) => void; size?: 'sm' | 'md'; label?: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const v = hover ?? value ?? 0
  const readOnly = !onChange
  const set = (n: number) => onChange?.(n === value ? 0 : n)
  return (
    <div className={`stars ${size === 'sm' ? 'sm' : ''}`} role={readOnly ? 'img' : 'slider'} aria-label={`${label}: ${value ?? 0} / 5`}
      aria-valuemin={0} aria-valuemax={5} aria-valuenow={value ?? 0} tabIndex={readOnly ? undefined : 0}
      onKeyDown={(e) => {
        if (readOnly) return
        // keyboard steps set the value directly (the click "same star clears" toggle must not apply at the max)
        // ratings are 1-5 in half steps (0 = no rating), matching the API's validation
        if (e.key === 'ArrowRight' || e.key === 'ArrowUp') { e.preventDefault(); onChange?.(Math.min(5, Math.max(1, (value ?? 0) + 0.5))) }
        if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') { e.preventDefault(); const v = (value ?? 0) - 0.5; onChange?.(v < 1 ? 0 : v) }
      }}
      onMouseLeave={() => setHover(null)}>
      {[1, 2, 3, 4, 5].map((n) => {
        const fill = v >= n ? 1 : v >= n - 0.5 ? 0.5 : 0
        const id = `half-${n}-${size}`
        const svg = (
          <svg viewBox="0 0 24 24">
            <defs><linearGradient id={id}><stop offset="50%" stopColor="var(--amber)" /><stop offset="50%" stopColor="var(--ink-4)" /></linearGradient></defs>
            <path d={STAR} fill={fill === 1 ? 'var(--amber)' : fill === 0.5 ? `url(#${id})` : 'var(--ink-4)'} />
          </svg>
        )
        if (readOnly) return <span key={n} style={{ lineHeight: 0 }}>{svg}</span>
        return (
          <button key={n} type="button" tabIndex={-1} aria-hidden
            onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setHover(n > 1 && e.clientX - r.left < r.width / 2 ? n - 0.5 : n) }}
            onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); set(n > 1 && e.clientX - r.left < r.width / 2 ? n - 0.5 : n) }}>
            {svg}
          </button>
        )
      })}
    </div>
  )
}

export function SkeletonGrid({ n = 12, cls = 'grid' }: { n?: number; cls?: string }) {
  return (
    <div className={cls} aria-busy="true" aria-label="Yükleniyor">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="stack" style={{ ['--gap' as string]: '10px' }}>
          <div className="skeleton" style={{ aspectRatio: '2/3' }} />
          <div className="skeleton" style={{ height: 12, width: '70%' }} />
        </div>
      ))}
    </div>
  )
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="state">
      <div className="icon">{icon ?? <IFilm />}</div>
      <h3>{title}</h3>
      {children}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state" role="alert">
      <div className="icon" style={{ color: 'var(--ember)' }}>!</div>
      <h3>Bir şeyler ters gitti</h3>
      <p>{message}</p>
      {onRetry && <button className="btn" onClick={onRetry}>Tekrar dene</button>}
    </div>
  )
}

export function Spinner() {
  return <div className="spinner" role="status" aria-label="Yükleniyor" />
}

export function Modal({ children, onClose, label }: { children: ReactNode; onClose: () => void; label: string }) {
  return (
    <div className="modal-backdrop" onClick={onClose} onKeyDown={(e) => e.key === 'Escape' && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={label} onClick={(e) => e.stopPropagation()}>
        {children}
      </div>
    </div>
  )
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" aria-label={label} checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span />
    </label>
  )
}
