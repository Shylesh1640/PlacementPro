// One-time setup: virtualenv, Python and Node dependencies, database, seed data and models.
// Cross-platform (Windows, macOS, Linux); uses only Node built-ins so it works on a fresh clone.
import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync, writeFileSync, copyFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

export const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const windows = process.platform === 'win32'
export const venvPython = join(root, '.venv', windows ? 'Scripts/python.exe' : 'bin/python')
const stampFile = join(root, '.venv', '.setup-stamp')

function run(command, args, options = {}) {
  console.log(`\n> ${command} ${args.join(' ')}`)
  const result = spawnSync(command, args, { cwd: root, stdio: 'inherit', ...options })
  if (result.status !== 0) {
    console.error(`Setup step failed: ${command} ${args.join(' ')}`)
    process.exit(result.status || 1)
  }
}

// npm is a .cmd script on Windows, so it has to go through the shell.
const npm = (command) => run(command, [], { shell: true })

function findPython() {
  const candidates = windows
    ? [['py', ['-3']], ['python', []], ['python3', []]]
    : [['python3', []], ['python', []]]
  for (const [command, args] of candidates) {
    const check = spawnSync(command, [...args, '-c', 'import sys; sys.exit(sys.version_info < (3, 10))'])
    if (check.status === 0) return [command, args]
  }
  console.error('Python 3.10 or newer is required. Install it from https://www.python.org/downloads/')
  process.exit(1)
}

function stamp() {
  const hash = createHash('sha256')
  for (const file of ['backend/requirements.txt', 'package.json', 'frontend/package.json',
    'scripts/download_models.py']) {
    hash.update(readFileSync(join(root, file)))
  }
  return hash.digest('hex')
}

export function isSetUp() {
  return [venvPython, join(root, 'node_modules', 'concurrently'), join(root, 'frontend', 'node_modules'),
    join(root, 'models', 'readiness', 'model.joblib'), join(root, 'models', 'all-MiniLM-L6-v2', 'model.onnx'),
    join(root, 'frontend', 'public', 'models', 'wasm'), stampFile].every(existsSync)
    && readFileSync(stampFile, 'utf8') === stamp()
}

export function setup() {
  const [major] = process.versions.node.split('.').map(Number)
  if (major < 20) {
    console.error('Node.js 20.19+ or 22.12+ is required.')
    process.exit(1)
  }
  if (!existsSync(venvPython)) {
    const [command, args] = findPython()
    run(command, [...args, '-m', 'venv', '.venv'])
  }
  run(venvPython, ['-m', 'pip', 'install', '--disable-pip-version-check', '-q', '-r', 'backend/requirements.txt'])
  npm('npm install --no-fund --no-audit')
  npm('npm install --no-fund --no-audit --prefix frontend')
  if (!existsSync(join(root, '.env'))) copyFileSync(join(root, '.env.example'), join(root, '.env'))
  run(venvPython, ['scripts/download_models.py'])
  run(venvPython, ['-c', 'from backend.db import init_db; init_db()'])
  writeFileSync(stampFile, stamp())
  console.log('\nSetup complete.')
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) setup()
