import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MovieCard, Poster, Reasons, Stars } from './ui'

afterEach(cleanup)

describe('Stars', () => {
  function Harness({ initial = 0 }: { initial?: number }) {
    const [v, setV] = useState<number>(initial)
    return <Stars value={v} onChange={setV} label="Test" />
  }

  it('is a keyboard-operable slider with half-star steps', () => {
    render(<Harness />)
    const s = screen.getByRole('slider', { name: /Test/ })
    expect(s.getAttribute('aria-valuenow')).toBe('0')
    fireEvent.keyDown(s, { key: 'ArrowRight' })
    fireEvent.keyDown(s, { key: 'ArrowRight' })
    fireEvent.keyDown(s, { key: 'ArrowRight' })
    expect(s.getAttribute('aria-valuenow')).toBe('2') // 0 -> 1 (minimum rating) -> 1.5 -> 2
    fireEvent.keyDown(s, { key: 'ArrowLeft' })
    expect(s.getAttribute('aria-valuenow')).toBe('1.5')
  })

  it('steps from 1 straight back to 0 (no 0.5 rating, which the API rejects)', () => {
    render(<Harness initial={1} />)
    const s = screen.getByRole('slider')
    fireEvent.keyDown(s, { key: 'ArrowLeft' })
    expect(s.getAttribute('aria-valuenow')).toBe('0')
  })

  it('never goes above 5 or below 0', () => {
    render(<Harness initial={5} />)
    const s = screen.getByRole('slider')
    fireEvent.keyDown(s, { key: 'ArrowUp' })
    expect(s.getAttribute('aria-valuenow')).toBe('5')
  })

  it('is read-only (img role) without onChange', () => {
    render(<Stars value={3.5} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Puan: 3.5 / 5')
    expect(screen.queryByRole('slider')).toBeNull()
  })
})

describe('Poster', () => {
  it('falls back to a generated cover when the image fails', () => {
    const { container } = render(<Poster movie={{ title: 'Heat', year: 1995, poster_url: 'https://upload.wikimedia.org/x.jpg' }} />)
    const img = screen.getByAltText('Heat afişi')
    expect(img.getAttribute('referrerpolicy')).toBe('no-referrer')
    fireEvent.error(img)
    expect(screen.queryByAltText('Heat afişi')).toBeNull()
    expect(container.querySelector('.poster-fallback')?.textContent).toContain('Heat')
  })
})

describe('text rendering is escaped (XSS)', () => {
  it('renders reason / title markup as plain text', () => {
    const evil = '<img src=x onerror="window.__pwned=1">'
    const onerr = vi.fn()
    window.addEventListener('error', onerr)
    const { container } = render(
      <MemoryRouter>
        <MovieCard movie={{ id: 1, title: evil, year: 2000, poster_url: null, genres: ['Drama'], runtime: 90 }} />
        <Reasons reasons={[{ type: 'x', text: evil }]} />
      </MemoryRouter>,
    )
    expect(container.querySelector('img[src="x"]')).toBeNull()
    expect(screen.getByText(evil, { selector: 'li' })).toBeTruthy()
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined()
  })
})
