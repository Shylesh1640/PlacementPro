// `npm run dev`: set up on first use, then run the Flask backend and the Vite frontend together.
import { isSetUp, root, setup, venvPython } from './setup.mjs'

if (!isSetUp()) setup()

const { default: concurrently } = await import('concurrently')
const { result } = concurrently(
  [
    { name: 'api', command: `"${venvPython}" -m backend.app`, prefixColor: 'blue' },
    { name: 'web', command: 'npm run dev --prefix frontend', prefixColor: 'green' },
  ],
  { cwd: root, killOthersOn: ['failure', 'success'] },
)
result.catch(() => process.exit(1))
