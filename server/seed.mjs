import { rmSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dir = dirname(fileURLToPath(import.meta.url))
const dbPath = process.env.PLACEMENTPRO_DB ?? join(__dir, 'placementpro.sqlite')

const reset = process.argv.includes('--reset')
if (reset) {
  for (const suffix of ['', '-wal', '-shm']) {
    rmSync(`${dbPath}${suffix}`, { force: true })
  }
  console.log('Removed existing SQLite database.')
}

const { initDatabase } = await import('./db.mjs')
initDatabase({ verbose: true })

const { seedDemoData } = await import('./demo-seed.mjs')
seedDemoData({ verbose: true })

console.log('Database ready:', dbPath)
