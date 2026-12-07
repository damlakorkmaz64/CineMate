export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Opts = { method?: string; body?: unknown; signal?: AbortSignal }

export async function api<T = unknown>(path: string, opts: Opts = {}): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: opts.method ?? 'GET',
    credentials: 'same-origin',
    signal: opts.signal,
    headers: {
      ...(opts.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      'X-Requested-With': 'cinemate', // CSRF guard required by the API for state-changing calls
    },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  })
  if (res.status === 204) return undefined as T
  let data: unknown = null
  try {
    data = await res.json()
  } catch {
    /* empty body */
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail
    const msg = typeof detail === 'string' ? detail : res.status === 429 ? 'Çok fazla istek, biraz bekle.' : 'Bir şeyler ters gitti.'
    throw new ApiError(res.status, msg)
  }
  return data as T
}

export const qs = (o: Record<string, string | number | boolean | undefined | null>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

// ---------- types
export type MovieCard = { id: number; title: string; year: number | null; poster_url: string | null; genres: string[]; runtime: number | null; rating?: number }
export type Reason = { type: string; text: string; tags?: string[]; movie_id?: number }
export type RecItem = MovieCard & { match?: number; reasons: Reason[]; similarity?: number; fit?: Record<string, number> }
export type Entry = {
  movie_id: number; watched: boolean; watched_on: string | null; rating: number | null; favorite: boolean; watchlist: boolean
  not_interested: boolean; review: string | null; updated_at: string | null
}
export type MovieFull = MovieCard & {
  original_title: string | null; overview: string | null; language: string | null; countries: string[]; directors: string[]; cast: string[]
  themes: string[]; keywords: string[]; num_ratings: number; avg_rating: number; imdb_id: string | null; tmdb_id: number | null
  wikidata_id: string | null; wiki_url: string | null; popularity_pct: number; my?: Entry | null
  poster_credit: { source: string; license: string | null; license_url: string | null; artist: string | null; page: string | null } | null
  reviews: { username: string; display_name: string; avatar: string; rating: number | null; review: string; updated_at: string }[]
}
export type Me = {
  id: number; email: string; username: string; display_name: string; bio: string; avatar: string; birth_date: string
  fav_genres: string[]; languages: string[]; discovery_mode: 'mainstream' | 'balanced' | 'explorer'; discover_enabled: boolean
  profile_private: boolean; hide_history: boolean; onboarded: boolean; created_at: string; can_match: boolean; is_guest: boolean
}
export type PublicUser = { id: number; username: string; display_name: string; avatar: string; bio: string; fav_genres: string[]; is_demo: boolean }
export type FriendCard = {
  user: PublicUser; compatibility: number; confidence: number; reasons: string[]; favorites: MovieCard[]; common_watched_count: number
  common_watched: MovieCard[]; common_favorites: MovieCard[]; top_themes: string[]; history_hidden: boolean
}
export type MatchSummary = {
  id: number; user: PublicUser; compatibility: number; created_at: string; unread: number
  last_message: { body: string; mine: boolean; created_at: string } | null
}
export type ChatMessage = { id: number; match_id: number; sender_id: number; mine: boolean; body: string; movie: MovieCard | null; created_at: string; read: boolean }
export type Intent = {
  genres: string[]; exclude_genres: string[]; year_min: number | null; year_max: number | null; runtime_max: number | null; runtime_min: number | null
  languages: string[]; themes: string[]; avoid_themes: string[]; references: string[]; mood: string | null; hidden_gems: boolean; popular: boolean
} | null
export type Stats = {
  watched: number; rated: number; avg_rating: number | null; hours: number; favorites: number; top_genres: [string, number][]
  decades: [string, number][]; top_directors: [string, number][]; top_actors: [string, number][]; languages: [string, number][]
  rating_distribution: [string, number][]; by_month: [string, number][]
}
