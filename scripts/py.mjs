// Run a command with the project's virtualenv Python on any OS.
import { spawnSync } from 'node:child_process'
import { root, venvPython } from './setup.mjs'

process.exit(spawnSync(venvPython, process.argv.slice(2), { cwd: root, stdio: 'inherit' }).status ?? 1)
