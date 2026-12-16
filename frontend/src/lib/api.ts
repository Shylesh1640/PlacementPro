const TOKEN_KEY = 'pp_token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (token: string | null) =>
  token ? localStorage.setItem(TOKEN_KEY, token) : localStorage.removeItem(TOKEN_KEY)

export class ApiError extends Error {
  status: number
  code?: string
  constructor(message: string, status: number, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let response: Response
  try {
    response = await fetch(`/api${path}`, { ...init, headers })
  } catch {
    throw new ApiError('Cannot reach the server. Is it running?', 0)
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    if (response.status === 401 && token && !path.startsWith('/auth/login')) {
      setToken(null)
      window.location.assign('/login')
    }
    throw new ApiError(data.error || 'Request failed.', response.status, data.code)
  }
  return response
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
})

export const api = {
  get: <T = any>(path: string): Promise<T> => send(path).then((r) => r.json()),
  post: <T = any>(path: string, body: unknown = {}): Promise<T> => send(path, json('POST', body)).then((r) => r.json()),
  put: <T = any>(path: string, body: unknown = {}): Promise<T> => send(path, json('PUT', body)).then((r) => r.json()),
  del: <T = any>(path: string): Promise<T> => send(path, json('DELETE')).then((r) => r.json()),
  upload: <T = any>(path: string, file: File | null): Promise<T> => {
    const form = new FormData()
    if (file) form.append('file', file)
    return send(path, { method: 'POST', body: form }).then((r) => r.json())
  },
  blob: (path: string) => send(path).then((r) => r.blob()),
}

export async function download(path: string, filename: string) {
  const url = URL.createObjectURL(await api.blob(path))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
