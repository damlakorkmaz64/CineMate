import { expect, type Page } from '@playwright/test'

const H = { 'X-Requested-With': 'cinemate' }
let n = 0

/** Unique throw-away test identity (local e2e DB only). */
export function identity(prefix = 'e2e') {
  const id = `${prefix}${Date.now().toString(36)}${(n++).toString(36)}`.slice(0, 28)
  return { username: id, email: `${id}@example.com`, password: `Test-${id}-9`, display_name: 'Test Kullanıcı', birth_date: '1995-05-05' }
}

/** Register + onboard through the API (shares cookies with the page) for tests that start past onboarding. */
export async function signUpFast(page: Page, opts: { discover?: boolean } = {}) {
  const who = identity()
  const r = await page.request.post('/api/auth/register', { data: who, headers: H })
  expect(r.status()).toBe(201)
  const pool = await (await page.request.get('/api/movies/onboarding?seed=0')).json() as { id: number }[]
  const ratings = Object.fromEntries(pool.slice(0, 14).map((m, i) => [m.id, i % 3 === 0 ? 3 : 4.5]))
  const ob = await page.request.post('/api/me/onboarding', {
    data: { ratings, favorites: pool.slice(0, 2).map((m) => m.id), fav_genres: ['Drama', 'Crime'], discovery_mode: 'balanced' }, headers: H,
  })
  expect(ob.ok()).toBeTruthy()
  if (opts.discover) {
    const p = await page.request.patch('/api/me/privacy', { data: { discover_enabled: true }, headers: H })
    expect(p.ok()).toBeTruthy()
  }
  return who
}
