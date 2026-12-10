import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { setTimeout } from 'node:timers/promises'

const root = fileURLToPath(new URL('.', import.meta.url))
const vite = fileURLToPath(new URL('./node_modules/vite/bin/vite.js', import.meta.url))
const port = process.env.BULKREFS_API_PORT || '8765'
const server = spawn(process.env.PYTHON || 'python', ['server.py', '--port', port], {
  cwd: root,
  stdio: 'inherit',
  env: { ...process.env, BULKREFS_PUBLIC_ORIGIN: '' },
})
let client
let closing = false

function stop(code) {
  if (closing) return
  closing = true
  for (const process of [server, client]) {
    if (process?.pid && process.exitCode === null) process.kill()
  }
  process.exitCode = code
}

function monitor(child) {
  child.on('error', (error) => { console.error(error.message); stop(1) })
  child.on('exit', (code) => stop(code ?? 1))
}

for (const signal of ['SIGINT', 'SIGTERM']) process.once(signal, () => stop(0))
if (process.connected) process.once('disconnect', () => stop(0))
monitor(server)

for (let attempt = 0; attempt < 50 && !closing; attempt += 1) {
  await setTimeout(120)
  try {
    const response = await fetch('http://127.0.0.1:' + port + '/api/health')
    if (!response.ok || closing) continue
    client = spawn(process.execPath, [vite, ...process.argv.slice(2)], { cwd: root, stdio: 'inherit' })
    monitor(client)
    break
  } catch {
    // Keep polling while Python starts up.
  }
}

if (!client && !closing) {
  console.error('The local processing server did not start.')
  stop(1)
}
