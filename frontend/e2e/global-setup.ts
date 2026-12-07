import { spawn, spawnSync } from 'node:child_process'
import path from 'node:path'

/**
 * Starts the isolated E2E server (throw-away data/e2e.db) and returns a teardown that stops it.
 * Done here instead of `webServer` because on Windows the venv launcher spawns the real interpreter as a
 * child process, and Playwright's webServer shutdown leaves that child running (port stays busy).
 */
export const PORT = 8765

export default async function globalSetup() {
  const root = path.resolve(import.meta.dirname, '..', '..')
  const win = process.platform === 'win32'
  const python = path.join(root, '.venv', win ? 'Scripts' : 'bin', win ? 'python.exe' : 'python')
  const proc = spawn(python, ['-m', 'cinemate.e2e_server', '--port', String(PORT)], {
    cwd: path.join(root, 'backend'),
    stdio: ['ignore', 'inherit', 'inherit'],
  })
  let exited = false
  proc.on('exit', () => { exited = true })

  const deadline = Date.now() + 240_000
  for (;;) {
    if (exited) throw new Error('E2E server exited during start-up')
    try {
      const r = await fetch(`http://127.0.0.1:${PORT}/api/health`)
      if (r.ok) break
    } catch { /* not up yet */ }
    if (Date.now() > deadline) throw new Error('E2E server did not start in time')
    await new Promise((r) => setTimeout(r, 1000))
  }

  return async () => {
    if (exited || proc.pid === undefined) return
    if (win) spawnSync(path.join(process.env.SystemRoot ?? 'C:\\Windows', 'System32', 'taskkill.exe'), ['/PID', String(proc.pid), '/T', '/F'], { stdio: 'ignore' })
    else proc.kill('SIGTERM')
  }
}
