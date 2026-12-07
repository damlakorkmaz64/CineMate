import { Link } from 'react-router-dom'
import { IPeople } from '../components/Icons'
import { Avatar, Empty, ErrorState, Spinner } from '../components/ui'
import { api, type MatchSummary } from '../lib/api'
import { timeAgo } from '../lib/format'
import { useAsync, useTitle } from '../lib/hooks'

export default function Matches() {
  useTitle('Eşleşmeler')
  const ms = useAsync((s) => api<MatchSummary[]>('/matches', { signal: s }), [])
  return (
    <div className="container page stack" style={{ ['--gap' as string]: '24px', maxWidth: 900 }}>
      <div className="spread">
        <div className="stack" style={{ ['--gap' as string]: '6px' }}><span className="eyebrow">Sinema arkadaşların</span><h1>Eşleşmeler</h1></div>
        <Link to="/friends" className="btn btn-primary">Yeni insanlar keşfet</Link>
      </div>
      {ms.error && <ErrorState message={ms.error} onRetry={ms.reload} />}
      {ms.loading && !ms.data && <Spinner />}
      {ms.data?.length === 0 && (
        <Empty title="Henüz eşleşmen yok" icon={<IPeople />}>
          <p>Arkadaş keşfinde sağa kaydırdığın biri seni de beğenirse burada görünür.</p>
          <Link to="/friends" className="btn btn-primary">Keşfe başla</Link>
        </Empty>
      )}
      <div className="cols">
        {ms.data?.map((m) => (
          <article key={m.id} className="panel stack" style={{ ['--gap' as string]: '14px' }}>
            <div className="row" style={{ ['--gap' as string]: '14px', flexWrap: 'nowrap' }}>
              <Avatar name={m.user.display_name} avatar={m.user.avatar} size={56} />
              <div style={{ minWidth: 0, flex: 1 }}>
                <div className="row" style={{ ['--gap' as string]: '8px' }}><h3>{m.user.display_name}</h3>{m.user.is_demo && <span className="badge-demo">Demo</span>}</div>
                <div className="faint" style={{ fontSize: '0.82rem' }}>@{m.user.username} · {timeAgo(m.created_at)} önce eşleştiniz</div>
              </div>
              <div className="compat"><div className="pct" style={{ fontSize: '1.7rem' }}>%{m.compatibility}</div></div>
            </div>
            <p className="muted" style={{ fontSize: '0.88rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {m.last_message ? `${m.last_message.mine ? 'Sen: ' : ''}${m.last_message.body}` : 'Henüz mesaj yok — ilk adımı at!'}
            </p>
            <div className="row">
              <Link to={`/messages/${m.id}`} className="btn btn-sm btn-primary">Mesajlar{m.unread ? ` (${m.unread})` : ''}</Link>
              <Link to={`/matches/${m.id}`} className="btn btn-sm">Birlikte ne izlesek?</Link>
            </div>
          </article>
        ))}
      </div>
    </div>
  )
}
