import { db, uuid, now, toDbValue, fromDbRow } from './db.mjs'
import { sendJson, readJson } from './auth.mjs'

// Tables the REST layer is allowed to touch.
const TABLES = new Set([
  'profiles', 'students', 'skills', 'student_skills', 'projects', 'internships',
  'certifications', 'question_bank', 'assessments', 'assessment_questions',
  'assessment_attempts', 'attempt_answers', 'assessment_results', 'readiness_scores',
  'skill_gap_reports', 'proctoring_rules', 'proctoring_events', 'companies', 'jobs',
  'job_skills', 'job_matches', 'applications', 'interviews', 'placements',
  'notifications', 'audit_logs', 'readiness_weights',
])

/**
 * Foreign-key relationships used to resolve PostgREST embedded selects.
 * `from` holds the FK column `fk` pointing at `to`.
 */
const RELATIONS = [
  { from: 'students', to: 'profiles', fk: 'profile_id' },
  { from: 'companies', to: 'profiles', fk: 'profile_id' },
  { from: 'notifications', to: 'profiles', fk: 'user_id' },
  { from: 'audit_logs', to: 'profiles', fk: 'performed_by' },
  { from: 'readiness_weights', to: 'profiles', fk: 'updated_by' },
  { from: 'readiness_scores', to: 'students', fk: 'student_id', unique: true },
  { from: 'skill_gap_reports', to: 'students', fk: 'student_id' },
  { from: 'student_skills', to: 'students', fk: 'student_id' },
  { from: 'projects', to: 'students', fk: 'student_id' },
  { from: 'internships', to: 'students', fk: 'student_id' },
  { from: 'certifications', to: 'students', fk: 'student_id' },
  { from: 'assessment_attempts', to: 'students', fk: 'student_id' },
  { from: 'assessment_attempts', to: 'assessments', fk: 'assessment_id' },
  { from: 'assessment_questions', to: 'assessments', fk: 'assessment_id' },
  { from: 'assessment_questions', to: 'question_bank', fk: 'question_id' },
  { from: 'attempt_answers', to: 'assessment_attempts', fk: 'attempt_id' },
  { from: 'attempt_answers', to: 'question_bank', fk: 'question_id' },
  { from: 'assessment_results', to: 'assessment_attempts', fk: 'attempt_id' },
  { from: 'assessment_results', to: 'students', fk: 'student_id' },
  { from: 'assessment_results', to: 'assessments', fk: 'assessment_id' },
  { from: 'student_skills', to: 'skills', fk: 'skill_id' },
  { from: 'job_matches', to: 'students', fk: 'student_id' },
  { from: 'job_matches', to: 'jobs', fk: 'job_id' },
  { from: 'applications', to: 'students', fk: 'student_id' },
  { from: 'applications', to: 'jobs', fk: 'job_id' },
  { from: 'interviews', to: 'students', fk: 'student_id' },
  { from: 'interviews', to: 'jobs', fk: 'job_id' },
  { from: 'interviews', to: 'companies', fk: 'company_id' },
  { from: 'placements', to: 'students', fk: 'student_id', unique: true },
  { from: 'placements', to: 'jobs', fk: 'job_id' },
  { from: 'placements', to: 'companies', fk: 'company_id' },
  { from: 'proctoring_events', to: 'assessment_attempts', fk: 'attempt_id' },
  { from: 'jobs', to: 'companies', fk: 'company_id' },
  { from: 'job_skills', to: 'jobs', fk: 'job_id' },
  { from: 'job_skills', to: 'skills', fk: 'skill_id' },
]

const RESERVED_QUERY_KEYS = new Set(['select', 'order', 'limit', 'offset', 'on_conflict', 'columns'])

function q(identifier) {
  return `"${String(identifier).replace(/"/g, '""')}"`
}

function normalizeValue(raw) {
  if (raw === 'null' || raw === 'NULL') return null
  if (raw === 'true') return 1
  if (raw === 'false') return 0
  return raw
}

// ─── SELECT AST ────────────────────────────────────────────────────

function splitTopLevel(str, sep = ',') {
  const parts = []
  let depth = 0
  let quoted = false
  let current = ''
  for (const ch of str) {
    if (ch === '"') quoted = !quoted
    if (!quoted) {
      if (ch === '(') depth++
      else if (ch === ')') depth--
      else if (ch === sep && depth === 0) {
        parts.push(current)
        current = ''
        continue
      }
    }
    current += ch
  }
  if (current.trim()) parts.push(current)
  return parts
}

export function parseSelect(selectStr) {
  const ast = { star: false, fields: [], embeds: [] }
  const source = (selectStr ?? '*').replace(/\s+/g, '')
  for (const rawPart of splitTopLevel(source)) {
    const part = rawPart.trim()
    if (!part) continue
    if (part === '*') {
      ast.star = true
      continue
    }
    const embedMatch = part.match(/^([A-Za-z0-9_]+)(?::([A-Za-z0-9_]+))?\(([\s\S]*)\)$/)
    // handle alias first: alias:table(...)
    const aliasMatch = part.match(/^([A-Za-z0-9_]+):([A-Za-z0-9_]+)(?:!inner|!left)?\(([\s\S]*)\)$/)
    if (aliasMatch) {
      ast.embeds.push({ alias: aliasMatch[1], table: aliasMatch[2], select: aliasMatch[3] })
      continue
    }
    if (embedMatch) {
      ast.embeds.push({ alias: embedMatch[1], table: embedMatch[1], select: embedMatch[3] })
      continue
    }
    ast.fields.push(part)
  }
  return ast
}

function relationFor(currentTable, embedTable) {
  const direct = RELATIONS.find(r => r.from === currentTable && r.to === embedTable)
  if (direct) return { ...direct, toOne: true }
  const reverse = RELATIONS.find(r => r.from === embedTable && r.to === currentTable)
  if (reverse) return { ...reverse, toOne: Boolean(reverse.unique) }
  return null
}

function embedRows(currentRow, currentTable, embedTable) {
  const relation = relationFor(currentTable, embedTable)
  if (!relation) return { relation: null, rows: [] }
  let rows = []
  if (relation.from === currentTable) {
    const fkValue = currentRow[relation.fk]
    if (fkValue != null) {
      rows = db.prepare(`select * from ${q(embedTable)} where id = ?`).all(fkValue)
    }
  } else {
    rows = db.prepare(`select * from ${q(embedTable)} where ${q(relation.fk)} = ?`).all(currentRow.id)
  }
  return { relation, rows }
}

function projectRow(rawRow, ast, table) {
  const row = fromDbRow(table, rawRow)
  let out
  if (ast.star) out = { ...row }
  else out = {}

  for (const field of ast.fields) {
    if (field === 'count') continue
    out[field] = row[field] ?? null
  }

  for (const embed of ast.embeds) {
    const { relation, rows } = embedRows(rawRow, table, embed.table)
    if (!relation) {
      out[embed.alias] = embed.select === 'count' ? [{ count: 0 }] : null
      continue
    }
    const subAst = parseSelect(embed.select)

    if (embed.select === 'count') {
      out[embed.alias] = [{ count: rows.length }]
      continue
    }

    if (relation.toOne) {
      out[embed.alias] = rows.length ? projectRow(rows[0], subAst, embed.table) : null
    } else {
      out[embed.alias] = rows.map(r => projectRow(r, subAst, embed.table))
    }
  }
  return out
}

function projectRows(rawRows, ast, table) {
  return rawRows.map(r => projectRow(r, ast, table))
}

// ─── Filters ───────────────────────────────────────────────────────

function parseInList(value) {
  const inner = value.replace(/^\(/, '').replace(/\)$/, '')
  if (!inner.trim()) return []
  return splitTopLevel(inner).map(v => normalizeValue(v.replace(/^"(.*)"$/, '$1').trim()))
}

function buildFilter(key, raw) {
  let negate = false
  let expr = raw
  if (expr.startsWith('not.')) {
    negate = true
    expr = expr.slice(4)
  }
  const dot = expr.indexOf('.')
  const op = dot === -1 ? 'eq' : expr.slice(0, dot)
  const value = dot === -1 ? '' : expr.slice(dot + 1)
  const column = q(key)

  let clause
  let params = []
  switch (op) {
    case 'eq':
    case 'neq': {
      const v = normalizeValue(value)
      if (v === null) {
        clause = `${column} IS ${op === 'eq' ? '' : 'NOT '}NULL`
      } else {
        clause = `${column} ${op === 'eq' ? '=' : '!='} ?`
        params = [v]
      }
      break
    }
    case 'gt':
    case 'gte':
    case 'lt':
    case 'lte': {
      const operators = { gt: '>', gte: '>=', lt: '<', lte: '<=' }
      clause = `${column} ${operators[op]} ?`
      params = [normalizeValue(value)]
      break
    }
    case 'like':
    case 'ilike': {
      clause = `${column} ${op === 'like' ? 'LIKE' : 'LIKE'} ?`
      params = [value.replace(/\*/g, '%')]
      break
    }
    case 'is': {
      const v = normalizeValue(value)
      if (v === null) clause = `${column} IS NULL`
      else clause = `${column} IS ${v ? 'NOT NULL' : 'NULL'}`
      break
    }
    case 'in': {
      const list = parseInList(value)
      if (!list.length) {
        clause = '0 = 1'
      } else {
        clause = `${column} IN (${list.map(() => '?').join(',')})`
        params = list
      }
      break
    }
    default:
      clause = '1 = 1'
  }

  return { clause: negate ? `NOT (${clause})` : clause, params }
}

/** Resolve a dotted filter like `jobs.company_id=eq.<id>` into parent ids. */
function resolveDottedFilter(table, dottedKey, raw) {
  const [embedTable, column] = dottedKey.split('.')
  if (!embedTable || !column) return null
  const relation = RELATIONS.find(r => r.from === table && r.to === embedTable)
  if (!relation) return null

  const dot = raw.indexOf('.')
  const op = dot === -1 ? 'eq' : raw.slice(0, dot)
  const value = dot === -1 ? '' : raw.slice(dot + 1)
  if (op !== 'eq') return null

  const ids = db
    .prepare(`select id from ${q(embedTable)} where ${q(column)} = ?`)
    .all(normalizeValue(value))
    .map(r => r.id)
  if (!ids.length) return { clause: '0 = 1', params: [] }
  return {
    clause: `${q(relation.fk)} IN (${ids.map(() => '?').join(',')})`,
    params: ids,
  }
}

function buildWhere(table, searchParams) {
  const clauses = []
  const params = []
  for (const [key, raw] of searchParams.entries()) {
    if (RESERVED_QUERY_KEYS.has(key)) continue
    if (key.includes('.')) {
      const resolved = resolveDottedFilter(table, key, raw)
      if (resolved) {
        clauses.push(resolved.clause)
        params.push(...resolved.params)
      }
      continue
    }
    const { clause, params: p } = buildFilter(key, raw)
    clauses.push(clause)
    params.push(...p)
  }
  return { sql: clauses.length ? ` where ${clauses.join(' and ')}` : '', params }
}

function buildOrder(searchParams) {
  const specs = []
  for (const value of searchParams.getAll('order')) {
    for (const part of splitTopLevel(value)) {
      const segments = part.trim().split('.')
      const column = segments[0]
      if (!column) continue
      const direction = segments.includes('desc') ? 'desc' : 'asc'
      specs.push(`${q(column)} ${direction}`)
    }
  }
  return specs.length ? ` order by ${specs.join(', ')}` : ''
}

function buildLimit(searchParams) {
  const limit = parseInt(searchParams.get('limit') ?? '', 10)
  const offset = parseInt(searchParams.get('offset') ?? '', 10)
  let sql = ''
  const params = []
  if (Number.isFinite(limit) && limit >= 0) {
    sql += ' limit ?'
    params.push(limit)
    if (Number.isFinite(offset) && offset > 0) {
      sql += ' offset ?'
      params.push(offset)
    }
  } else if (Number.isFinite(offset) && offset > 0) {
    sql += ' limit -1 offset ?'
    params.push(offset)
  }
  return { sql, params }
}

function wantsRepresentation(req) {
  return String(req.headers['prefer'] ?? '').includes('return=representation')
}

function wantsCount(req) {
  return /count=(exact|planned|estimated)/.test(String(req.headers['prefer'] ?? ''))
}

function wantsObject(req) {
  return String(req.headers['accept'] ?? '').includes('application/vnd.pgrst.object+json')
}

function uniqueConflictColumns(table) {
  // Used when upsert is called without an explicit on_conflict.
  return ['id']
}

function tableHasId(table) {
  const columns = db.prepare(`pragma table_info(${q(table)})`).all()
  return columns.some(c => c.name === 'id')
}

function buildInsertSql(table, row, onConflict, columns) {
  const cols = columns.filter(c => row[c] !== undefined)
  const placeholders = cols.map(() => '?')
  let sql = `insert into ${q(table)} (${cols.map(q).join(',')}) values (${placeholders.join(',')})`
  if (onConflict?.length) {
    // Never overwrite the primary key / creation timestamp on merge; PostgREST
    // only updates the supplied payload columns, and `id`/`created_at` may be
    // generated server-side here.
    const updates = cols.filter(c => !onConflict.includes(c) && c !== 'id' && c !== 'created_at')
    if (updates.length) {
      sql += ` on conflict (${onConflict.map(q).join(',')}) do update set ${updates
        .map(c => `${q(c)} = excluded.${q(c)}`)
        .join(', ')}`
    } else {
      sql += ` on conflict (${onConflict.map(q).join(',')}) do nothing`
    }
  }
  return { sql, cols }
}

function rowForInsert(table, input) {
  const row = { ...input }
  if (tableHasId(table) && !row.id) row.id = uuid()
  if (!row.created_at && hasColumn(table, 'created_at')) row.created_at = now()
  if (!row.updated_at && hasColumn(table, 'updated_at')) row.updated_at = now()
  return row
}

function hasColumn(table, column) {
  return db.prepare(`pragma table_info(${q(table)})`).all().some(c => c.name === column)
}

function doInsert(res, req, table, searchParams, body) {
  const rows = Array.isArray(body) ? body : [body]
  const onConflictParam = searchParams.get('on_conflict')
  const merge = String(req.headers['prefer'] ?? '').includes('resolution=merge-duplicates')
  const onConflict = merge ? (onConflictParam ? onConflictParam.split(',') : uniqueConflictColumns(table)) : null

  const inserted = []
  for (const input of rows) {
    const row = rowForInsert(table, input)
    const columns = Object.keys(row)
    const { sql, cols } = buildInsertSql(table, row, onConflict, columns)
    const params = cols.map(c => toDbValue(table, c, row[c]))
    try {
      db.prepare(sql).run(...params)
    } catch (err) {
      const unique = String(err?.message ?? '').toLowerCase().includes('unique')
      return sendJson(res, unique ? 409 : 400, {
        code: unique ? '23505' : '40000',
        message: err?.message ?? 'Insert failed',
        details: '',
        hint: '',
      })
    }
    // Read the persisted row back so generated defaults and upserts are reflected.
    let persisted
    if (onConflict?.length) {
      const where = onConflict.map(c => `${q(c)} = ?`).join(' and ')
      persisted = db.prepare(`select * from ${q(table)} where ${where}`).get(...onConflict.map(c => row[c]))
    } else if (row.id) {
      persisted = db.prepare(`select * from ${q(table)} where id = ?`).get(row.id)
    }
    if (persisted) inserted.push(persisted)
  }

  if (!wantsRepresentation(req)) {
    res.writeHead(201)
    return res.end()
  }

  const ast = parseSelect(searchParams.get('select') ?? '*')
  const projected = projectRows(inserted, ast, table)
  if (wantsObject(req)) {
    if (projected.length === 1) return sendJson(res, 201, projected[0])
    return sendJson(res, 406, {
      code: 'PGRST116',
      message: 'JSON object requested, multiple (or no) rows returned',
      details: `Results contain ${projected.length} rows`,
      hint: null,
    })
  }
  return sendJson(res, 201, projected)
}

function doUpdate(res, req, table, searchParams, body) {
  const patch = { ...body }
  if (hasColumn(table, 'updated_at') && patch.updated_at === undefined) patch.updated_at = now()
  const columns = Object.keys(patch)
  if (!columns.length) return sendJson(res, 400, { code: '40000', message: 'No fields to update' })

  const where = buildWhere(table, searchParams)
  const ast = parseSelect(searchParams.get('select') ?? '*')

  // Capture affected rows before updating when we need representation.
  const affectedSql = `select * from ${q(table)}${where.sql}`
  const before = wantsRepresentation(req) ? db.prepare(affectedSql).all(...where.params) : []

  const sql = `update ${q(table)} set ${columns.map(c => `${q(c)} = ?`).join(', ')}${where.sql}`
  const params = [...columns.map(c => toDbValue(table, c, patch[c])), ...where.params]
  try {
    const info = db.prepare(sql).run(...params)
    if (!wantsRepresentation(req)) {
      res.writeHead(204)
      return res.end()
    }
    // Re-read rows by id where possible.
    let rows
    if (before.length && before[0].id !== undefined) {
      const ids = before.map(r => r.id)
      rows = db.prepare(`select * from ${q(table)} where id in (${ids.map(() => '?').join(',')})`).all(...ids)
    } else {
      rows = db.prepare(affectedSql).all(...where.params)
    }
    const projected = projectRows(rows, ast, table)
    if (wantsObject(req)) {
      if (projected.length === 1) return sendJson(res, 200, projected[0])
      return sendJson(res, 406, {
        code: 'PGRST116',
        message: 'JSON object requested, multiple (or no) rows returned',
        details: `Results contain ${projected.length} rows`,
        hint: null,
      })
    }
    return sendJson(res, 200, projected, { 'Content-Range': rangeHeader(0, rows.length, rows.length) })
    void info
  } catch (err) {
    const unique = String(err?.message ?? '').toLowerCase().includes('unique')
    return sendJson(res, unique ? 409 : 400, {
      code: unique ? '23505' : '40000',
      message: err?.message ?? 'Update failed',
      details: '',
      hint: '',
    })
  }
}

function doDelete(res, req, table, searchParams) {
  const where = buildWhere(table, searchParams)
  const ast = parseSelect(searchParams.get('select') ?? '*')
  const rows = wantsRepresentation(req)
    ? db.prepare(`select * from ${q(table)}${where.sql}`).all(...where.params)
    : []
  db.prepare(`delete from ${q(table)}${where.sql}`).run(...where.params)
  if (!wantsRepresentation(req)) {
    res.writeHead(204)
    return res.end()
  }
  return sendJson(res, 200, projectRows(rows, ast, table))
}

function rangeHeader(start, end, total) {
  if (total === 0) return `*/0`
  return `${start}-${Math.max(start, end - 1)}/${total}`
}

// ─── Router ────────────────────────────────────────────────────────

export async function handleRest(req, res, url) {
  const match = url.pathname.match(/^\/rest\/v1\/([^/]+)$/)
  if (!match) return false
  const table = match[1]
  if (!TABLES.has(table)) {
    sendJson(res, 404, { code: '42P01', message: `relation "${table}" does not exist`, details: '', hint: '' })
    return true
  }

  const method = req.method
  const searchParams = url.searchParams

  try {
    if (method === 'GET' || method === 'HEAD') {
      const where = buildWhere(table, searchParams)
      const order = buildOrder(searchParams)
      const limit = buildLimit(searchParams)

      let total = 0
      if (wantsCount(req) || method === 'HEAD') {
        total = db.prepare(`select count(*) as c from ${q(table)}${where.sql}`).get(...where.params).c
      }

      const rows = db
        .prepare(`select * from ${q(table)}${where.sql}${order}${limit.sql}`)
        .all(...where.params, ...limit.params)

      const headers = {}
      if (wantsCount(req) || method === 'HEAD') {
        const offset = parseInt(searchParams.get('offset') ?? '0', 10) || 0
        headers['Content-Range'] = rangeHeader(offset, offset + rows.length, total)
        headers['Range-Unit'] = 'items'
      }

      if (method === 'HEAD') {
        res.writeHead(200, headers)
        return res.end(), true
      }

      const ast = parseSelect(searchParams.get('select') ?? '*')
      const projected = projectRows(rows, ast, table)
      if (wantsObject(req)) {
        if (projected.length === 1) return sendJson(res, 200, projected[0], headers), true
        return sendJson(
          res,
          406,
          {
            code: 'PGRST116',
            message: 'JSON object requested, multiple (or no) rows returned',
            details: `Results contain ${projected.length} rows`,
            hint: null,
          },
          headers
        ), true
      }
      return sendJson(res, 200, projected, headers), true
    }

    if (method === 'POST') {
      const body = await readJson(req)
      doInsert(res, req, table, searchParams, body)
      return true
    }

    if (method === 'PATCH') {
      const body = await readJson(req)
      doUpdate(res, req, table, searchParams, body)
      return true
    }

    if (method === 'DELETE') {
      doDelete(res, req, table, searchParams)
      return true
    }
  } catch (err) {
    sendJson(res, 400, {
      code: '40000',
      message: err?.message ?? 'Query failed',
      details: '',
      hint: '',
    })
    return true
  }

  return false
}
