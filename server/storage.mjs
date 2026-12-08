import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs'
import { join, dirname, extname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { uuid } from './db.mjs'
import { sendJson } from './auth.mjs'

const __dir = dirname(fileURLToPath(import.meta.url))
const STORAGE_ROOT = join(__dir, 'storage')

const MIME = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.webp': 'image/webp',
  '.pdf': 'application/pdf',
  '.txt': 'text/plain',
  '.json': 'application/json',
  '.doc': 'application/msword',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
}

function safeJoin(bucket, path) {
  const clean = path.split('/').filter(p => p && p !== '..' && p !== '.').join('/')
  return join(STORAGE_ROOT, bucket, clean)
}

function readBody(req) {
  return new Promise(resolve => {
    const chunks = []
    req.on('data', c => chunks.push(c))
    req.on('end', () => resolve(Buffer.concat(chunks)))
    req.on('error', () => resolve(Buffer.alloc(0)))
  })
}

async function extractFile(req) {
  const raw = await readBody(req)
  const contentType = String(req.headers['content-type'] ?? '')
  if (contentType.includes('multipart/form-data')) {
    try {
      const response = new Response(raw, { headers: { 'content-type': contentType } })
      const form = await response.formData()
      for (const value of form.values()) {
        if (typeof value !== 'string' && value && typeof value.arrayBuffer === 'function') {
          return Buffer.from(await value.arrayBuffer())
        }
      }
    } catch {
      // fall through to raw bytes
    }
  }
  return raw
}

export async function handleStorage(req, res, url) {
  if (!url.pathname.startsWith('/storage/v1/')) return false

  const rest = url.pathname.replace(/^\/storage\/v1\//, '')
  const parts = rest.split('/')
  const method = req.method

  // GET /object/public/<bucket>/<path>  |  GET /object/<bucket>/<path>
  if (method === 'GET' && parts[0] === 'object') {
    const isPublic = parts[1] === 'public'
    const bucket = isPublic ? parts[2] : parts[1]
    const path = (isPublic ? parts.slice(3) : parts.slice(2)).join('/')
    const filePath = safeJoin(bucket, decodeURIComponent(path))
    if (!existsSync(filePath)) {
      res.writeHead(404)
      return res.end('Not found'), true
    }
    const data = readFileSync(filePath)
    res.writeHead(200, {
      'Content-Type': MIME[extname(filePath).toLowerCase()] ?? 'application/octet-stream',
      'Content-Length': data.length,
      'Access-Control-Allow-Origin': '*',
    })
    return res.end(data), true
  }

  // POST/PUT /object/<bucket>/<path>  (upload)
  if ((method === 'POST' || method === 'PUT') && parts[0] === 'object') {
    const bucket = parts[1]
    const path = parts.slice(2).join('/')
    const filePath = safeJoin(bucket, decodeURIComponent(path))
    mkdirSync(dirname(filePath), { recursive: true })
    const data = await extractFile(req)
    writeFileSync(filePath, data)
    return sendJson(res, 200, { Id: uuid(), Key: `${bucket}/${path}` }), true
  }

  // DELETE /object/<bucket>/<path>
  if (method === 'DELETE' && parts[0] === 'object') {
    const bucket = parts[1]
    const path = parts.slice(2).join('/')
    const filePath = safeJoin(bucket, decodeURIComponent(path))
    try {
      const { rmSync } = await import('node:fs')
      rmSync(filePath, { force: true })
    } catch {
      // ignore
    }
    return sendJson(res, 200, {}), true
  }

  sendJson(res, 404, { message: `Unsupported storage route: ${rest}` })
  return true
}
