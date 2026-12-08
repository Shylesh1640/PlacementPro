import { createServer } from 'node:http'
import { initDatabase } from './db.mjs'
import { handleAuth } from './auth.mjs'
import { handleRest } from './rest.mjs'
import { handleStorage } from './storage.mjs'
import { seedDemoData } from './demo-seed.mjs'

const PORT = Number(process.env.PORT ?? 54321)
const HOST = process.env.HOST ?? '0.0.0.0'

initDatabase({ verbose: true })
if (process.env.SKIP_DEMO !== '1') seedDemoData({ verbose: true })

function corsHeaders(req) {
  const origin = req.headers.origin ?? '*'
  return {
    'Access-Control-Allow-Origin': origin,
    'Access-Control-Allow-Methods': 'GET,HEAD,POST,PUT,PATCH,DELETE,OPTIONS',
    'Access-Control-Allow-Headers':
      'apikey, authorization, content-type, accept, prefer, range, x-client-info, x-upsert, x-metadata, content-profile, accept-profile, cache-control, content-encoding, x-supabase-api-version',
    'Access-Control-Expose-Headers': 'content-range, range-unit, x-total-count, content-profile',
    'Access-Control-Max-Age': '86400',
    Vary: 'Origin',
  }
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', `http://${req.headers.host ?? 'localhost'}`)

  if (req.method === 'OPTIONS') {
    // Send CORS headers for preflight
    for (const [key, value] of Object.entries(corsHeaders(req))) {
      res.setHeader(key, value)
    }
    res.writeHead(204)
    return res.end()
  }

  for (const [key, value] of Object.entries(corsHeaders(req))) {
    res.setHeader(key, value)
  }

  if (url.pathname === '/' || url.pathname === '/health') {
    const body = JSON.stringify({ status: 'ok', service: 'placementpro-local', backend: 'sqlite' })
    res.writeHead(200, { 'Content-Type': 'application/json' })
    return res.end(body)
  }

  try {
    if (url.pathname.startsWith('/auth/v1/')) {
      if (await handleAuth(req, res, url)) return
    }
    if (url.pathname.startsWith('/rest/v1/')) {
      if (await handleRest(req, res, url)) return
    }
    if (url.pathname.startsWith('/storage/v1/')) {
      if (await handleStorage(req, res, url)) return
    }
    res.writeHead(404, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify({ message: `Not found: ${req.method} ${url.pathname}` }))
  } catch (err) {
    console.error('Unhandled request error:', err)
    if (!res.headersSent) {
      res.writeHead(500, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify({ message: String(err?.message ?? err) }))
    }
  }
})

server.listen(PORT, HOST, () => {
  console.log('\nPlacementPro local backend (SQLite)')
  console.log(`  API:      http://localhost:${PORT}`)
  console.log(`  REST:     http://localhost:${PORT}/rest/v1`)
  console.log(`  Auth:     http://localhost:${PORT}/auth/v1`)
  console.log(`  Storage:  http://localhost:${PORT}/storage/v1`)
  console.log('  Demo logins (password PlacementPro@2026):')
  console.log('    admin@placementpro.dev')
  console.log('    rahul.sharma@student.placementpro.dev')
  console.log('    recruit@google.placementpro.dev\n')
})
