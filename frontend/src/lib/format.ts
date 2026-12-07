export const GENRE_TR: Record<string, string> = {
  Action: 'Aksiyon', Adventure: 'Macera', Animation: 'Animasyon', Children: 'Aile', Comedy: 'Komedi', Crime: 'Suç',
  Documentary: 'Belgesel', Drama: 'Dram', Fantasy: 'Fantastik', 'Film-Noir': 'Kara Film', Horror: 'Korku', IMAX: 'IMAX',
  Musical: 'Müzikal', Mystery: 'Gizem', Romance: 'Romantik', 'Sci-Fi': 'Bilim Kurgu', Thriller: 'Gerilim', War: 'Savaş', Western: 'Western',
}
export const ALL_GENRES = Object.keys(GENRE_TR).filter((g) => g !== 'IMAX')
export const genreTr = (g: string) => GENRE_TR[g] ?? g

export const LANGUAGES = ['English', 'French', 'Spanish', 'Italian', 'German', 'Japanese', 'Korean', 'Turkish', 'Hindi', 'Mandarin Chinese', 'Swedish', 'Danish', 'Russian', 'Persian']
export const LANG_TR: Record<string, string> = {
  English: 'İngilizce', French: 'Fransızca', Spanish: 'İspanyolca', Italian: 'İtalyanca', German: 'Almanca', Japanese: 'Japonca', Korean: 'Korece',
  Turkish: 'Türkçe', Hindi: 'Hintçe', 'Mandarin Chinese': 'Çince', Swedish: 'İsveççe', Danish: 'Danca', Russian: 'Rusça', Persian: 'Farsça',
}
export const langTr = (l: string) => LANG_TR[l] ?? l

export const runtime = (m: number | null | undefined) => (m ? `${Math.floor(m / 60) ? `${Math.floor(m / 60)} sa ` : ''}${m % 60} dk` : null)

export function timeAgo(iso: string) {
  const d = (Date.now() - new Date(iso).getTime()) / 1000
  if (d < 60) return 'şimdi'
  if (d < 3600) return `${Math.floor(d / 60)} dk`
  if (d < 86400) return `${Math.floor(d / 3600)} sa`
  if (d < 604800) return `${Math.floor(d / 86400)} g`
  return new Date(iso).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short' })
}

export const clock = (iso: string) => new Date(iso).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' })

/** Deterministic warm gradient for poster fallbacks and avatars. */
export function hueFor(s: string) {
  let h = 0
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0
  return h % 360
}

export const AVATARS: Record<string, [string, string]> = {
  'reel-1': ['#f0b54a', '#e4553f'], 'reel-2': ['#5ec2b7', '#2f6f9f'], 'reel-3': ['#e9a3c9', '#8e5ba8'], 'reel-4': ['#f3ede4', '#a99b88'],
  'reel-5': ['#9ad27f', '#3f8f6b'], 'reel-6': ['#ff9a6b', '#b2324b'], 'reel-7': ['#a7b7ff', '#4b4fb8'], 'reel-8': ['#ffd27f', '#c98b2a'],
  'reel-9': ['#7fd3d3', '#3b6e8f'], 'reel-10': ['#d3a27f', '#6b3f2a'], 'reel-11': ['#c9c3ff', '#7a5fd1'], 'reel-12': ['#ffb4a6', '#c0603a'],
}
