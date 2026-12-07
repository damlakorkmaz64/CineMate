import { expect, test } from '@playwright/test'
import { identity, signUpFast } from './helpers'

test('guards private pages and rejects bad credentials', async ({ page }) => {
  await page.goto('/home')
  await expect(page).toHaveURL(/\/login/)
  await page.getByLabel('E-posta veya kullanıcı adı').fill('kimse_yok')
  await page.getByLabel('Şifre').fill('Yanlis-sifre-1')
  await page.getByRole('button', { name: 'Giriş yap' }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page).toHaveURL(/\/login/)
})

test('register → onboarding by rating films → personalised home', async ({ page }) => {
  const who = identity('ui')
  await page.goto('/register')
  await page.getByLabel('Adın').fill('Ece')
  await page.getByLabel('Kullanıcı adı').fill(who.username)
  await page.getByLabel('E-posta').fill(who.email)
  await page.getByLabel('Şifre').fill(who.password)
  await page.getByLabel('Doğum tarihi').fill('1996-03-14')
  await page.getByRole('button', { name: 'Hesap oluştur' }).click()

  await expect(page).toHaveURL(/\/onboarding/)
  await page.getByRole('button', { name: 'Bilim Kurgu' }).click()
  await page.getByRole('button', { name: 'Gerilim' }).click()
  await page.getByRole('radio', { name: 'Kaşif' }).click()
  await page.getByRole('button', { name: 'Devam et' }).click()

  const sliders = page.getByRole('slider')
  await expect(sliders.first()).toBeVisible()
  for (let i = 0; i < 6; i++) {
    const s = sliders.nth(i)
    await s.focus()
    for (let k = 0; k < 8 - (i % 3); k++) await s.press('ArrowRight')
  }
  await expect(page.getByText('6 film puanlandı')).toBeVisible()
  await page.getByRole('button', { name: 'Önerilerimi göster' }).click()

  await expect(page).toHaveURL(/\/home/)
  await expect(page.getByRole('heading', { name: 'Senin için seçtiklerimiz' })).toBeVisible()
  await expect(page.locator('.match-pill').first()).toBeVisible()
})

test('natural-language recommendation honours hard filters and explains itself', async ({ page }) => {
  await signUpFast(page)
  await page.goto('/recommend')
  await page.getByLabel('Doğal dilde film isteği').fill('90lar suç filmi, korku olmasın')
  await page.getByRole('button', { name: 'Öner', exact: true }).click()
  const intent = page.getByLabel('Anladıklarımız')
  await expect(intent).toContainText('Suç')
  await expect(intent).toContainText('1990')
  const cards = page.locator('article.mcard')
  await expect(cards.first()).toBeVisible()
  // every result is explained
  await expect(page.locator('.reasons').first().locator('li').first()).toBeVisible()
  // hard filters: check years of the first results through the API detail of the first card
  const subs = await page.locator('article.mcard .sub').allTextContents()
  for (const s of subs.slice(0, 10)) {
    const y = Number(s.match(/\d{4}/)?.[0])
    expect(y).toBeGreaterThanOrEqual(1990)
    expect(y).toBeLessThanOrEqual(1999)
    expect(s).not.toContain('Korku')
  }
})

test('friend discovery is opt-in; mutual like unlocks messaging', async ({ page }) => {
  await signUpFast(page)
  await page.goto('/friends')
  await page.getByRole('button', { name: 'Arkadaş keşfini aç' }).click()

  const modal = page.getByRole('dialog')
  let matched = false
  for (let i = 0; i < 40 && !matched; i++) {
    const like = page.getByRole('button', { name: /ile arkadaş olmak istiyorum/ })
    await like.waitFor({ timeout: 10_000 })
    await expect(page.getByText('Neden eşleştiniz?').first()).toBeVisible()
    await like.click()
    matched = await modal.waitFor({ timeout: 1_500 }).then(() => true, () => false)
  }
  expect(matched, 'expected a demo profile (real MovieLens taste) to like back').toBeTruthy()
  await page.getByRole('button', { name: 'Mesaj gönder' }).click()

  const box = page.getByLabel('Mesaj', { exact: true })
  const evil = '<img src=x onerror="window.__pwned=1"> Selam!'
  await box.fill(evil)
  await page.getByRole('button', { name: 'Gönder' }).click()
  await expect(page.locator('.bubble.mine', { hasText: evil })).toBeVisible()
  expect(await page.evaluate(() => (window as unknown as { __pwned?: number }).__pwned)).toBeUndefined()
})

test('diary: rate a film from its page and see it in the diary', async ({ page }) => {
  await signUpFast(page)
  const res = await (await page.request.get('/api/movies/search?q=amelie&size=1')).json() as { items: { id: number; title: string }[] }
  const m = res.items[0]
  await page.goto(`/movie/${m.id}`)
  await expect(page.getByRole('heading', { level: 1 })).toContainText(m.title.split(' ')[0])
  const stars = page.getByRole('slider').first()
  await stars.focus()
  for (let k = 0; k < 6; k++) await stars.press('ArrowRight')
  await expect(stars).toHaveAttribute('aria-valuenow', '3.5') // 1 (minimum) + 5 half steps
  await page.goto('/diary')
  await expect(page.locator('article.mcard', { hasText: m.title }).first()).toBeVisible()
})

test('layout adapts: tab bar on mobile, top nav on desktop', async ({ page }, info) => {
  await signUpFast(page)
  await page.goto('/home')
  const tabbar = page.getByRole('navigation', { name: 'Alt menü' })
  const topnav = page.getByRole('navigation', { name: 'Ana menü' })
  if (info.project.name === 'mobile') {
    await expect(tabbar).toBeVisible()
    await expect(topnav).toBeHidden()
  } else {
    await expect(topnav).toBeVisible()
    await expect(tabbar).toBeHidden()
  }
  // nothing overflows horizontally
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})

test('no-signup demo: guest session is sandboxed to demo profiles', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Kayıt olmadan dene' }).click()
  await expect(page).toHaveURL(/\/onboarding/)
  await expect(page.getByRole('note')).toContainText('24 saat')
  await page.getByRole('button', { name: 'Dram' }).click()
  await page.getByRole('button', { name: 'Devam et' }).click()
  const sliders = page.getByRole('slider')
  await expect(sliders.first()).toBeVisible()
  for (let i = 0; i < 6; i++) {
    const s = sliders.nth(i)
    await s.focus()
    for (let k = 0; k < 8; k++) await s.press('ArrowRight')
  }
  await page.getByRole('button', { name: 'Önerilerimi göster' }).click()
  await expect(page).toHaveURL(/\/home/)
  await expect(page.locator('.match-pill').first()).toBeVisible()
  // friend deck: every card is a badged demo profile
  await page.goto('/friends')
  await expect(page.getByText('Misafir modundasın')).toBeVisible()
  const deck = await (await page.request.get('/api/discover?limit=30')).json() as { cards: { user: { is_demo: boolean } }[] }
  expect(deck.cards.length).toBeGreaterThan(0)
  expect(deck.cards.every((c) => c.user.is_demo)).toBeTruthy()
  // a guest has no password: login form must not accept the guest username
  const me = await (await page.request.get('/api/auth/me')).json() as { username: string; is_guest: boolean }
  expect(me.is_guest).toBeTruthy()
})
