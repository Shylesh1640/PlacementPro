import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../lib/api'
import { cn } from '../lib/utils'
import { Button, Card } from './ui'

/** Load a GET endpoint with loading and error state. `reload()` refetches without flashing. */
export function useLoad<T = any>(path: string) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const latest = useRef('')

  const reload = useCallback(async () => {
    latest.current = path
    try {
      const result = await api.get<T>(path)
      if (latest.current === path) {
        setData(result)
        setError('')
      }
    } catch (e) {
      if (latest.current === path) setError((e as Error).message)
    }
  }, [path])

  useEffect(() => { reload() }, [reload])
  return { data, error, reload }
}

/** Run an action, tracking busy state and showing success or error text. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const run = async (action: () => Promise<unknown>, success = '') => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await action()
      setMessage(success)
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, message, run }
}

export const Spinner = () => (
  <div className="flex justify-center p-10" role="status" aria-label="Loading">
    <div className="h-8 w-8 animate-spin rounded-full border-4 border-primary-tint border-t-primary" />
  </div>
)

export function Notice({ error, message }: { error?: string; message?: string }) {
  if (!error && !message) return null
  return (
    <div role={error ? 'alert' : 'status'}
      className={cn('mb-4 rounded-btn border px-3 py-2 text-sm',
        error ? 'border-red-200 bg-red-50 text-red-700' : 'border-green-200 bg-green-50 text-green-700')}>
      {error || message}
    </div>
  )
}

export function Loaded<T>({ data, error, reload, children }: {
  data: T | null; error: string; reload: () => void; children: (data: T) => ReactNode
}) {
  if (data) return <>{error && <Notice error={error} />}{children(data)}</>
  if (error) return <Card><Notice error={error} /><Button variant="secondary" onClick={reload}>Try again</Button></Card>
  return <Spinner />
}

export const Empty = ({ children }: { children: ReactNode }) => (
  <p className="rounded-card border border-dashed border-border bg-white p-8 text-center text-sm text-muted">{children}</p>
)

export function Page({ title, subtitle, actions, children }: {
  title: string; subtitle?: string; actions?: ReactNode; children: ReactNode
}) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-heading">{title}</h1>
          {subtitle && <p className="text-sm text-body">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  )
}

export function Table({ head, rows, empty }: { head: string[]; rows: ReactNode[][]; empty: string }) {
  if (!rows.length) return <Empty>{empty}</Empty>
  return (
    <div className="overflow-x-auto rounded-card border border-border bg-white">
      <table className="w-full text-left text-sm">
        <thead className="bg-gray-50 text-xs uppercase text-muted">
          <tr>{head.map((h) => <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((cells, i) => (
            <tr key={i} className="border-t border-border align-top">
              {cells.map((cell, j) => <td key={j} className="px-3 py-2 text-body">{cell}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const Chips = ({ items, variant }: { items: string[]; variant: 'good' | 'bad' | 'plain' }) =>
  items.length ? (
    <span className="flex flex-wrap gap-1">
      {items.map((s) => (
        <span key={s} className={cn('rounded-full px-2 py-0.5 text-xs',
          variant === 'good' ? 'bg-success-light text-success' : variant === 'bad' ? 'bg-red-100 text-red-700'
            : 'bg-gray-100 text-gray-600')}>{s}</span>
      ))}
    </span>
  ) : <span className="text-xs text-muted">None</span>
