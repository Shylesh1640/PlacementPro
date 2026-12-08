import { createHmac, randomBytes, scryptSync, timingSafeEqual } from 'node:crypto'
import { db, uuid, now } from './db.mjs'

const JWT_SECRET = process.env.JWT_SECRET ?? 'placementpro-local-dev-secret-change-me'
const ACCESS_TTL = 60 * 60 // 1 hour
const REFRESH_TTL = 60 * 60 * 24 * 30 // 30 days

// ─── JWT helpers ───────────────────────────────────────────────────

function b64url(input) {
  return Buffer.from(input).toString('base64url')
}

function b64urlDecode(input) {
  return Buffer.from(input, 'base64url').toString('utf8')
}

function signJwt(payload, ttlSeconds) {
  const header = { alg: 'HS256', typ: 'JWT' }
  const iat = Math.floor(Date.now() / 1000)
  const body = { ...payload, iat, exp: iat + ttlSeconds }
  const data = `${b64url(JSON.stringify(header))}.${b64url(JSON.stringify(body))}`
  const sig = createHmac('sha256', JWT_SECRET).update(data).digest('base64url')
  return `${data}.${sig}`
}

export function verifyJwt(token) {
  if (!token || typeof token !== 'string') return null
  const parts = token.split('.')
  if (parts.length !== 3) return null
  const data = `${parts[0]}.${parts[1]}`
  const expected = createHmac('sha256', JWT_SECRET).update(data).digest('base64url')
  const a = Buffer.from(expected)
  const b = Buffer.from(parts[2])
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null
  try {
    const payload = JSON.parse(b64urlDecode(parts[1]))
    if (payload.exp && payload.exp < Math.floor(Date.now() / 1000)) return null
    return payload
  } catch {
    return null
  }
}

// ─── Password helpers ──────────────────────────────────────────────

export function hashPassword(password) {
  const salt = randomBytes(16).toString('hex')
  const hash = scryptSync(password, salt, 64).toString('hex')
  return `${salt}:${hash}`
}

export function verifyPassword(password, stored) {
  try {
    const [salt, hash] = String(stored).split(':')
    const derived = scryptSync(password, salt, 64)
    const expected = Buffer.from(hash, 'hex')
    return derived.length === expected.length && timingSafeEqual(derived, expected)
  } catch {
    return false
  }
}

// ─── User helpers ──────────────────────────────────────────────────

function parseMeta(raw) {
  try {
    return JSON.parse(raw || '{}')
  } catch {
    return {}
  }
}

export function findUserByEmail(email) {
  return db.prepare('select * from auth_users where lower(email) = lower(?)').get(email)
}

export function findUserById(id) {
  return db.prepare('select * from auth_users where id = ?').get(id)
}

export function toAuthUser(row) {
  const meta = parseMeta(row.user_metadata)
  return {
    id: row.id,
    aud: 'authenticated',
    role: 'authenticated',
    email: row.email,
    email_confirmed_at: row.created_at,
    confirmed_at: row.created_at,
    phone: '',
    last_sign_in_at: now(),
    app_metadata: { provider: 'email', providers: ['email'] },
    user_metadata: meta,
    identities: [],
    created_at: row.created_at,
    updated_at: row.updated_at,
  }
}

function makeSession(row) {
  const user = toAuthUser(row)
  const access_token = signJwt(
    {
      sub: row.id,
      email: row.email,
      role: 'authenticated',
      aud: 'authenticated',
      session_id: uuid(),
      user_metadata: parseMeta(row.user_metadata),
      app_metadata: { provider: 'email', providers: ['email'] },
    },
    ACCESS_TTL
  )
  const refresh_token = signJwt({ sub: row.id, type: 'refresh' }, REFRESH_TTL)
  return {
    access_token,
    token_type: 'bearer',
    expires_in: ACCESS_TTL,
    expires_at: Math.floor(Date.now() / 1000) + ACCESS_TTL,
    refresh_token,
    user,
  }
}

function ensureProfile(row) {
  const meta = parseMeta(row.user_metadata)
  const role = ['student', 'admin', 'partner'].includes(meta.role) ? meta.role : 'student'
  const fullName = meta.full_name || row.email.split('@')[0]
  db.prepare(
    `insert into profiles (id, email, full_name, role, created_at, updated_at)
     values (?, ?, ?, ?, ?, ?)
     on conflict (id) do update set email = excluded.email, full_name = excluded.full_name, role = excluded.role`
  ).run(row.id, row.email, fullName, role, row.created_at, row.updated_at)
}

function createUser({ email, password, user_metadata = {}, email_confirm = true }) {
  const id = uuid()
  const timestamp = now()
  db.prepare(
    `insert into auth_users (id, email, password_hash, user_metadata, created_at, updated_at)
     values (?, ?, ?, ?, ?, ?)`
  ).run(id, email, hashPassword(password), JSON.stringify(user_metadata ?? {}), timestamp, timestamp)
  const row = findUserById(id)
  ensureProfile(row)
  return row
}

// ─── HTTP helpers ──────────────────────────────────────────────────

export function sendJson(res, status, payload, extraHeaders = {}) {
  const body = JSON.stringify(payload)
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    ...extraHeaders,
  })
  res.end(body)
}

export function readJson(req) {
  return new Promise(resolve => {
    const chunks = []
    req.on('data', c => chunks.push(c))
    req.on('end', () => {
      const raw = Buffer.concat(chunks).toString('utf8')
      if (!raw) return resolve({})
      try {
        resolve(JSON.parse(raw))
      } catch {
        resolve({})
      }
    })
    req.on('error', () => resolve({}))
  })
}

function bearerUser(req) {
  const header = req.headers['authorization'] || ''
  const token = header.toLowerCase().startsWith('bearer ') ? header.slice(7) : ''
  const payload = verifyJwt(token)
  if (!payload?.sub) return null
  return findUserById(payload.sub) ?? null
}

function authError(res, status, message, code = '') {
  sendJson(res, status, { code: status, error_code: code, msg: message, message })
}

// ─── Router ────────────────────────────────────────────────────────

export async function handleAuth(req, res, url) {
  const path = url.pathname.replace(/^\/auth\/v1/, '')
  const method = req.method

  if (path === '/health') {
    return sendJson(res, 200, { version: 'local-sqlite', name: 'PlacementPro Local Auth' }), true
  }

  // POST /signup
  if (path === '/signup' && method === 'POST') {
    const body = await readJson(req)
    const email = String(body.email ?? '').trim()
    const password = String(body.password ?? '')
    if (!email || !password) return authError(res, 400, 'Email and password are required', 'validation_failed'), true
    if (findUserByEmail(email)) return authError(res, 400, 'User already registered', 'user_already_exists'), true

    const meta = { ...(body.data ?? {}) }
    const row = createUser({ email, password, user_metadata: meta })
    return sendJson(res, 200, makeSession(row)), true
  }

  // POST /token?grant_type=password|refresh_token
  if (path === '/token' && method === 'POST') {
    const grant = url.searchParams.get('grant_type')
    const body = await readJson(req)

    if (grant === 'password') {
      const row = findUserByEmail(String(body.email ?? ''))
      if (!row || !verifyPassword(String(body.password ?? ''), row.password_hash)) {
        return authError(res, 400, 'Invalid login credentials', 'invalid_credentials'), true
      }
      return sendJson(res, 200, makeSession(row)), true
    }

    if (grant === 'refresh_token') {
      const payload = verifyJwt(String(body.refresh_token ?? ''))
      if (!payload?.sub) return authError(res, 400, 'Invalid Refresh Token', 'refresh_token_not_found'), true
      const row = findUserById(payload.sub)
      if (!row) return authError(res, 400, 'Invalid Refresh Token', 'refresh_token_not_found'), true
      return sendJson(res, 200, makeSession(row)), true
    }

    return authError(res, 400, `Unsupported grant_type: ${grant}`, 'unsupported_grant_type'), true
  }

  // POST /logout
  if (path === '/logout' && method === 'POST') {
    res.writeHead(204)
    return res.end(), true
  }

  // GET /user
  if (path === '/user' && method === 'GET') {
    const row = bearerUser(req)
    if (!row) return authError(res, 401, 'invalid claim: missing sub claim', 'bad_jwt'), true
    return sendJson(res, 200, toAuthUser(row)), true
  }

  // PUT /user  (update password / metadata)
  if (path === '/user' && method === 'PUT') {
    const row = bearerUser(req)
    if (!row) return authError(res, 401, 'invalid claim: missing sub claim', 'bad_jwt'), true
    const body = await readJson(req)
    if (body.password) {
      db.prepare('update auth_users set password_hash = ?, updated_at = ? where id = ?').run(
        hashPassword(String(body.password)),
        now(),
        row.id
      )
    }
    if (body.data && typeof body.data === 'object') {
      const merged = { ...parseMeta(row.user_metadata), ...body.data }
      db.prepare('update auth_users set user_metadata = ?, updated_at = ? where id = ?').run(
        JSON.stringify(merged),
        now(),
        row.id
      )
    }
    const fresh = findUserById(row.id)
    return sendJson(res, 200, toAuthUser(fresh)), true
  }

  // POST /admin/users  (create)
  if (path === '/admin/users' && method === 'POST') {
    const body = await readJson(req)
    const email = String(body.email ?? '').trim()
    const password = String(body.password ?? '')
    if (!email || !password) return authError(res, 400, 'Email and password are required', 'validation_failed'), true
    if (findUserByEmail(email)) return authError(res, 400, 'User already registered', 'user_already_exists'), true
    const row = createUser({
      email,
      password,
      user_metadata: body.user_metadata ?? body.data ?? {},
      email_confirm: body.email_confirm !== false,
    })
    return sendJson(res, 200, toAuthUser(row)), true
  }

  // GET /admin/users  (list)
  if (path === '/admin/users' && method === 'GET') {
    const page = Math.max(1, parseInt(url.searchParams.get('page') || '1', 10))
    const perPage = Math.max(1, parseInt(url.searchParams.get('per_page') || '50', 10))
    const total = db.prepare('select count(*) as c from auth_users').get().c
    const rows = db
      .prepare('select * from auth_users order by created_at limit ? offset ?')
      .all(perPage, (page - 1) * perPage)
    return sendJson(
      res,
      200,
      {
        users: rows.map(toAuthUser),
        aud: 'authenticated',
        nextPage: page * perPage < total ? page + 1 : null,
        lastPage: Math.max(1, Math.ceil(total / perPage)),
        total,
      },
      { 'x-total-count': String(total) }
    )
  }

  // DELETE /admin/users/:id
  const delMatch = path.match(/^\/admin\/users\/([^/]+)$/)
  if (delMatch && method === 'DELETE') {
    db.prepare('delete from auth_users where id = ?').run(delMatch[1])
    return sendJson(res, 200, {}), true
  }

  return false
}
