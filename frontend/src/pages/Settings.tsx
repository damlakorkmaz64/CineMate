import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { Avatar, Switch } from '../components/ui'
import { api, type Me, type PublicUser } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ALL_GENRES, AVATARS, genreTr, LANGUAGES, langTr } from '../lib/format'
import { useAsync, useTitle } from '../lib/hooks'
import { useToast } from '../lib/toast'
import { GUEST_NOTE } from '../components/Guest'

function Section({ title, desc, children }: { title: string; desc?: string; children: ReactNode }) {
  return (
    <section className="panel stack" style={{ ['--gap' as string]: '16px' }}>
      <div className="stack" style={{ ['--gap' as string]: '4px' }}><h2 style={{ fontSize: '1.3rem' }}>{title}</h2>{desc && <p className="muted" style={{ fontSize: '0.9rem' }}>{desc}</p>}</div>
      {children}
    </section>
  )
}

export default function Settings() {
  useTitle('Ayarlar')
  const { me, setMe } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const [p, setP] = useState({ display_name: me?.display_name ?? '', bio: me?.bio ?? '', avatar: me?.avatar ?? 'reel-1', fav_genres: me?.fav_genres ?? [], languages: me?.languages ?? [], discovery_mode: me?.discovery_mode ?? 'balanced' })
  const [pw, setPw] = useState({ current_password: '', new_password: '' })
  const [delPw, setDelPw] = useState('')
  const blocks = useAsync((s) => api<PublicUser[]>('/me/blocks', { signal: s }), [])
  if (!me) return null

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn()
      toast(ok)
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }
  const saveProfile = () => run(async () => setMe(await api<Me>('/me/profile', { method: 'PATCH', body: p })), 'Profil güncellendi')
  const privacy = (patch: Partial<Me>) => run(async () => setMe(await api<Me>('/me/privacy', { method: 'PATCH', body: patch })), 'Gizlilik ayarı kaydedildi')
  const toggle = (k: 'fav_genres' | 'languages', v: string) => setP((x) => ({ ...x, [k]: x[k].includes(v) ? x[k].filter((y) => y !== v) : [...x[k], v] }))

  const exportData = async () => {
    const data = await api('/me/export')
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `cinemate-${me.username}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const deleteAccount = async () => {
    if (!confirm('Hesabın ve tüm verilerin (günlük, listeler, eşleşmeler, mesajlar) kalıcı olarak silinecek. Bu işlem geri alınamaz. Emin misin?')) return
    try {
      await api('/me', { method: 'DELETE', body: { password: delPw } })
      setMe(null)
      nav('/', { replace: true })
    } catch (e) {
      toast((e as Error).message, 'error')
    }
  }

  return (
    <div className="container page stack" style={{ ['--gap' as string]: '22px', maxWidth: 820 }}>
      <h1>Ayarlar</h1>

      <Section title="Profil">
        <div className="row" role="radiogroup" aria-label="Avatar">
          {Object.keys(AVATARS).map((a) => (
            <button key={a} role="radio" aria-checked={p.avatar === a} aria-label={a} onClick={() => setP({ ...p, avatar: a })}
              style={{ background: 'none', border: 0, padding: 2, borderRadius: '50%', cursor: 'pointer', outline: p.avatar === a ? '2px solid var(--amber)' : 'none', outlineOffset: 2 }}>
              <Avatar name={p.display_name || '?'} avatar={a} size={42} />
            </button>
          ))}
        </div>
        <div className="field"><label htmlFor="dn">Görünen ad</label><input id="dn" className="input" maxLength={60} value={p.display_name} onChange={(e) => setP({ ...p, display_name: e.target.value })} /></div>
        <div className="field"><label htmlFor="bio">Biyografi</label><textarea id="bio" className="textarea" maxLength={300} value={p.bio} onChange={(e) => setP({ ...p, bio: e.target.value })} placeholder="Hangi filmler seni sen yapar?" /><span className="hint">{p.bio.length}/300</span></div>
        <div className="stack" style={{ ['--gap' as string]: '8px' }}>
          <span className="faint" style={{ fontSize: '0.82rem' }}>Favori türler</span>
          <div className="row" style={{ ['--gap' as string]: '6px' }}>{ALL_GENRES.map((g) => <button key={g} className={`chip ${p.fav_genres.includes(g) ? 'is-on' : ''}`} aria-pressed={p.fav_genres.includes(g)} onClick={() => toggle('fav_genres', g)}>{genreTr(g)}</button>)}</div>
        </div>
        <div className="stack" style={{ ['--gap' as string]: '8px' }}>
          <span className="faint" style={{ fontSize: '0.82rem' }}>Tercih ettiğin film dilleri (önerilerde hafifçe öne çıkar)</span>
          <div className="row" style={{ ['--gap' as string]: '6px' }}>{LANGUAGES.map((l) => <button key={l} className={`chip ${p.languages.includes(l) ? 'is-on' : ''}`} aria-pressed={p.languages.includes(l)} onClick={() => toggle('languages', l)}>{langTr(l)}</button>)}</div>
        </div>
        <div className="field">
          <label htmlFor="dm">Keşif tercihi</label>
          <select id="dm" className="select" value={p.discovery_mode} onChange={(e) => setP({ ...p, discovery_mode: e.target.value as Me['discovery_mode'] })}>
            <option value="mainstream">Popüler sinema</option><option value="balanced">Dengeli</option><option value="explorer">Kaşif — az bilinen filmler</option>
          </select>
        </div>
        <div><button className="btn btn-primary" onClick={saveProfile}>Kaydet</button></div>
      </Section>

      <Section title="Gizlilik" desc="Hassas bilgilerin (e-posta, doğum tarihi) hiçbir zaman başka kullanıcılara gösterilmez.">
        {[
          { k: 'discover_enabled' as const, t: 'Arkadaş keşfi', d: me.can_match ? 'Profilin uyumlu kişilerin destesinde görünür ve sen de keşfedebilirsin.' : '18 yaş ve üzeri kullanıcılara açıktır.', disabled: !me.can_match },
          { k: 'profile_private' as const, t: 'Gizli profil', d: 'Profilini ve istatistiklerini yalnızca eşleştiğin kişiler görebilir.' },
          { k: 'hide_history' as const, t: 'İzleme geçmişini gizle', d: 'Günlüğün, yorumların ve ortak film listen başkalarına gösterilmez (öneriler yine çalışır).' },
        ].map((o) => (
          <div key={o.k} className="spread" style={{ flexWrap: 'nowrap', opacity: o.disabled ? 0.5 : 1 }}>
            <div><div style={{ fontWeight: 600 }}>{o.t}</div><div className="muted" style={{ fontSize: '0.86rem' }}>{o.d}</div></div>
            {!o.disabled && <Switch checked={me[o.k]} onChange={(v) => privacy({ [o.k]: v })} label={o.t} />}
          </div>
        ))}
      </Section>

      <Section title="Engellenen kullanıcılar">
        {blocks.data?.length === 0 && <p className="faint">Kimseyi engellemedin.</p>}
        {blocks.data?.map((b) => (
          <div key={b.id} className="spread">
            <div className="row"><Avatar name={b.display_name} avatar={b.avatar} size={34} />{b.display_name} <span className="faint">@{b.username}</span></div>
            <button className="btn btn-sm" onClick={() => run(async () => { await api(`/users/${b.id}/block`, { method: 'DELETE' }); blocks.reload() }, 'Engel kaldırıldı')}>Engeli kaldır</button>
          </div>
        ))}
      </Section>

      {me.is_guest ? (
        <Section title="Misafir oturumu" desc={GUEST_NOTE}>
          <div className="row">
            <button className="btn btn-danger" onClick={deleteAccount}>Misafir oturumunu ve verilerini şimdi sil</button>
          </div>
        </Section>
      ) : (<>
      <Section title="Güvenlik">
        <div className="filters">
          <div className="field"><label htmlFor="cp">Mevcut şifre</label><input id="cp" type="password" className="input" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></div>
          <div className="field"><label htmlFor="np">Yeni şifre</label><input id="np" type="password" className="input" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></div>
        </div>
        <div className="row">
          <button className="btn" disabled={!pw.current_password || pw.new_password.length < 8} onClick={() => run(async () => { await api('/me/password', { method: 'POST', body: pw }); setPw({ current_password: '', new_password: '' }) }, 'Şifre değişti; diğer oturumlar kapatıldı')}>Şifreyi değiştir</button>
          <button className="btn btn-ghost" onClick={() => run(async () => { await api('/auth/logout-all', { method: 'POST' }); setMe(null); nav('/login') }, 'Tüm cihazlardan çıkış yapıldı')}>Tüm cihazlardan çıkış</button>
        </div>
      </Section>

      <Section title="Verilerin" desc="Tüm verilerinin bir kopyasını indirebilir ya da hesabını kalıcı olarak silebilirsin.">
        <div><button className="btn" onClick={exportData}>Verilerimi indir (JSON)</button></div>
        <hr className="divider" />
        <div className="field"><label htmlFor="dp">Hesabı silmek için şifreni gir</label><input id="dp" type="password" className="input" autoComplete="current-password" value={delPw} onChange={(e) => setDelPw(e.target.value)} /></div>
        <div><button className="btn btn-danger" disabled={!delPw} onClick={deleteAccount}>Hesabımı ve verilerimi sil</button></div>
      </Section>
      </>)}
    </div>
  )
}
