export function cn(...classes: (string | number | undefined | null | false)[]): string {
  return classes.filter(Boolean).join(' ')
}

export function formatDateTime(value: string): string {
  const iso = value.includes('T') ? value : `${value.replace(' ', 'T')}Z` // SQLite times are UTC
  return new Date(iso).toLocaleString('en-IN', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

export const readinessVariant = (category?: string | null) =>
  category === 'Ready' ? 'success' : category === 'Needs Improvement' ? 'warning'
    : category === 'At Risk' ? 'danger' : 'default'

export const label = (value: string) => value.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())

export const splitList = (value: string) => value.split(',').map((s) => s.trim()).filter(Boolean)
