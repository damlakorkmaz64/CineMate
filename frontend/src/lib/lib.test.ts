import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, qs } from './api'
import { genreTr, runtime, timeAgo } from './format'
import { cardTransform, decide, stampOpacity, SWIPE_DISTANCE } from './swipe'

describe('swipe decision', () => {
  it('ignores small drags', () => {
    expect(decide(20, 0)).toBeNull()
    expect(decide(-60, 0.1)).toBeNull()
  })
  it('likes / passes past the distance threshold', () => {
    expect(decide(SWIPE_DISTANCE + 1, 0)).toBe('like')
    expect(decide(-SWIPE_DISTANCE - 1, 0)).toBe('pass')
  })
  it('accepts a fast flick with a short drag but not a tiny jitter', () => {
    expect(decide(40, 1.2)).toBe('like')
    expect(decide(-40, -1.2)).toBe('pass')
    expect(decide(10, 2)).toBeNull()
  })
  it('scales the threshold on narrow cards', () => {
    expect(decide(90, 0, 300)).toBe('like') // 300 * 0.28 = 84
  })
  it('clamps rotation and stamp opacity', () => {
    expect(cardTransform(1000, 0)).toContain('rotate(18deg)')
    expect(cardTransform(-1000, 0)).toContain('rotate(-18deg)')
    expect(stampOpacity(5000)).toBe(1)
    expect(stampOpacity(0)).toBe(0)
  })
})

describe('format helpers', () => {
  it('translates genres and keeps unknown ones', () => {
    expect(genreTr('Sci-Fi')).toBe('Bilim Kurgu')
    expect(genreTr('Unknown')).toBe('Unknown')
  })
  it('formats runtime', () => {
    expect(runtime(125)).toBe('2 sa 5 dk')
    expect(runtime(45)).toBe('45 dk')
    expect(runtime(null)).toBeNull()
  })
  it('timeAgo treats offset-aware UTC timestamps correctly', () => {
    expect(timeAgo(new Date().toISOString())).toBe('şimdi')
    const twoHours = new Date(Date.now() - 2 * 3600e3).toISOString().replace('Z', '+00:00')
    expect(timeAgo(twoHours)).toBe('2 sa')
  })
})

describe('api client', () => {
  afterEach(() => vi.restoreAllMocks())

  it('sends the CSRF header and JSON body', async () => {
    const f = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ ok: 1 }), { status: 200 }))
    await expect(api('/x', { method: 'POST', body: { a: 1 } })).resolves.toEqual({ ok: 1 })
    const [url, init] = f.mock.calls[0]
    expect(url).toBe('/api/x')
    const h = init!.headers as Record<string, string>
    expect(h['X-Requested-With']).toBe('cinemate')
    expect(h['Content-Type']).toBe('application/json')
    expect(init!.body).toBe('{"a":1}')
  })
  it('surfaces server messages and maps 429', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Kullanıcı adı alınmış' }), { status: 409 }))
    await expect(api('/x')).rejects.toMatchObject({ status: 409, message: 'Kullanıcı adı alınmış' })
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response('', { status: 429 }))
    const err = (await api('/x').catch((e: unknown) => e)) as ApiError
    expect(err).toBeInstanceOf(ApiError)
    expect(err.message).toMatch(/Çok fazla istek/)
  })
  it('builds query strings skipping empty values', () => {
    expect(qs({ q: 'a b', page: 2, x: '', y: null, z: undefined })).toBe('?q=a+b&page=2')
    expect(qs({})).toBe('')
  })
})
