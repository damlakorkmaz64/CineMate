/** Pure swipe-gesture decision logic (unit tested). */
export const SWIPE_DISTANCE = 110 // px
export const SWIPE_VELOCITY = 0.55 // px/ms flick

export type Decision = 'like' | 'pass' | null

export function decide(dx: number, velocityX: number, width = 400): Decision {
  const threshold = Math.min(SWIPE_DISTANCE, width * 0.28)
  if (dx > threshold || (velocityX > SWIPE_VELOCITY && dx > 30)) return 'like'
  if (dx < -threshold || (velocityX < -SWIPE_VELOCITY && dx < -30)) return 'pass'
  return null
}

export function cardTransform(dx: number, dy: number) {
  const rot = Math.max(-18, Math.min(18, dx / 14))
  return `translate(${dx}px, ${dy * 0.25}px) rotate(${rot}deg)`
}

export const stampOpacity = (dx: number) => Math.min(1, Math.abs(dx) / SWIPE_DISTANCE)
