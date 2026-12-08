import { DatabaseSync } from 'node:sqlite'
import { randomUUID } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dir = dirname(fileURLToPath(import.meta.url))
const ROOT = join(__dir, '..')

export const DB_PATH = process.env.PLACEMENTPRO_DB ?? join(__dir, 'placementpro.sqlite')

/** Columns stored as JSON-encoded arrays in SQLite. */
export const ARRAY_COLUMNS = {
  projects: ['technologies'],
  assessments: ['eligible_departments'],
  jobs: ['required_skills', 'preferred_skills', 'eligible_departments'],
  job_matches: ['matched_skills', 'missing_skills', 'recommendations'],
  audit_logs: ['old_data', 'new_data'],
}

/** Columns stored as 0/1 integers but exposed as booleans. */
export const BOOLEAN_COLUMNS = {
  internships: ['completed'],
  proctoring_rules: ['notify_admin', 'is_active'],
  proctoring_events: ['reviewed'],
  assessments: ['is_active'],
  companies: ['verified'],
  jobs: ['is_open'],
  attempt_answers: ['is_correct'],
  notifications: ['is_read'],
}

export function uuid() {
  return randomUUID()
}

export function now() {
  return new Date().toISOString()
}

export const db = new DatabaseSync(DB_PATH)
db.exec('PRAGMA journal_mode = WAL;')
db.exec('PRAGMA foreign_keys = ON;')

/** Convert a JS value to something SQLite can bind for a given table/column. */
export function toDbValue(table, column, value) {
  if (value === undefined) return undefined
  if (value === null) return null
  if ((ARRAY_COLUMNS[table] ?? []).includes(column)) {
    return JSON.stringify(value ?? [])
  }
  if ((BOOLEAN_COLUMNS[table] ?? []).includes(column)) {
    return value ? 1 : 0
  }
  if (typeof value === 'boolean') return value ? 1 : 0
  if (typeof value === 'object') return JSON.stringify(value)
  return value
}

/** Convert a raw SQLite row to the PostgREST/JSON representation. */
export function fromDbRow(table, row) {
  if (!row) return row
  const out = {}
  const arrays = ARRAY_COLUMNS[table] ?? []
  const bools = BOOLEAN_COLUMNS[table] ?? []
  for (const [key, value] of Object.entries(row)) {
    if (arrays.includes(key)) {
      if (value == null) out[key] = null
      else {
        try {
          out[key] = JSON.parse(value)
        } catch {
          out[key] = []
        }
      }
    } else if (bools.includes(key)) {
      out[key] = value == null ? null : Boolean(value)
    } else {
      out[key] = value
    }
  }
  return out
}

function stripPublic(sql) {
  return sql.replace(/\bpublic\./g, '')
}

function runSeedFile(fileName) {
  const sql = readFileSync(join(ROOT, 'supabase', 'migrations', fileName), 'utf8')
  db.exec(stripPublic(sql))
}

/**
 * Link questions to assessments and create the default readiness weights row.
 * The base migrations create the assessment rows but never populate the join
 * table, so the UI would otherwise fall back to hardcoded demo questions.
 */
function seedDerivedData(verbose = false) {
  const linked = db.prepare('select count(*) as c from assessment_questions').get().c
  if (linked === 0) {
    const assessments = db.prepare('select id, category from assessments').all()
    const link = db.prepare(
      'insert or ignore into assessment_questions (id, assessment_id, question_id, order_index) values (?, ?, ?, ?)'
    )
    let total = 0
    for (const assessment of assessments) {
      const questions = db
        .prepare('select id from question_bank where category = ? order by rowid limit 10')
        .all(assessment.category)
      questions.forEach((question, index) => {
        link.run(uuid(), assessment.id, question.id, index + 1)
        total++
      })
    }
    if (verbose && total > 0) console.log(`  Linked ${total} questions to assessments.`)
  }

  const weights = db.prepare('select count(*) as c from readiness_weights').get().c
  if (weights === 0) {
    db.prepare(
      `insert into readiness_weights
        (id, academic_weight, aptitude_weight, programming_weight, communication_weight, internship_weight, projects_weight, updated_at)
       values (?, 25, 20, 20, 15, 10, 10, ?)`
    ).run(uuid(), now())
  }
}

/**
 * Create the schema if needed and load the base seed data (skills,
 * proctoring rules, assessments, question bank) exactly once.
 */
export function initDatabase({ verbose = false } = {}) {
  db.exec(readFileSync(join(__dir, 'schema.sql'), 'utf8'))

  const { c } = db.prepare('select count(*) as c from skills').get()
  if (c === 0) {
    if (verbose) console.log('Seeding base data from supabase/migrations ...')
    runSeedFile('002_seed_data.sql')
    runSeedFile('003_questions.sql')
    if (verbose) {
      const skills = db.prepare('select count(*) as c from skills').get().c
      const questions = db.prepare('select count(*) as c from question_bank').get().c
      console.log(`  Seeded ${skills} skills and ${questions} questions.`)
    }
  }
  seedDerivedData(verbose)
  return db
}

export function tableExists(name) {
  return Boolean(
    db.prepare("select 1 as ok from sqlite_master where type='table' and name = ?").get(name)
  )
}
