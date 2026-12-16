import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Bell, GraduationCap, LogOut, Menu } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { cn, formatDateTime } from '../lib/utils'

export interface NavItem { label: string; path: string; icon: ReactNode }

export function Layout({ items }: { items: NavItem[] }) {
  const { user, signOut } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [menu, setMenu] = useState(false)
  const [bell, setBell] = useState(false)
  const [notes, setNotes] = useState<{ notifications: any[]; unread: number }>({ notifications: [], unread: 0 })

  useEffect(() => {
    const load = () => api.get('/notifications').then(setNotes).catch(() => {})
    load()
    const timer = setInterval(load, 30000)
    return () => clearInterval(timer)
  }, [location.pathname])

  useEffect(() => { setMenu(false); setBell(false) }, [location.pathname])

  const toggleBell = () => {
    if (!bell && notes.unread) {
      api.post('/notifications/read').then(() => setNotes((n) => ({ ...n, unread: 0 }))).catch(() => {})
    }
    setBell(!bell)
  }

  return (
    <div className="flex min-h-screen">
      <aside className={cn('fixed inset-y-0 left-0 z-40 w-56 flex-col border-r border-border bg-white md:static md:flex',
        menu ? 'flex' : 'hidden')}>
        <div className="flex items-center gap-2.5 border-b border-border px-4 py-5">
          <GraduationCap size={22} className="text-primary" />
          <span className="text-sm font-bold text-heading">PlacementPro</span>
        </div>
        <nav className="flex-1 overflow-y-auto py-3">
          {items.map((item) => (
            <NavLink key={item.path} to={item.path} end={item.path.split('/').length === 2}
              className={({ isActive }) => cn('mx-2 mb-0.5 flex items-center gap-3 rounded-lg px-4 py-2.5 text-sm',
                isActive ? 'bg-sidebar-active font-medium text-primary' : 'text-body hover:bg-gray-50')}>
              {item.icon}<span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <button onClick={signOut}
          className="m-3 flex items-center gap-3 rounded-lg px-4 py-2.5 text-sm text-body hover:bg-red-50 hover:text-danger">
          <LogOut size={16} /> Logout
        </button>
      </aside>
      {menu && <div className="fixed inset-0 z-30 bg-black/30 md:hidden" onClick={() => setMenu(false)} />}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-border bg-white px-4 py-3">
          <button className="md:hidden" onClick={() => setMenu(true)} aria-label="Open menu"><Menu size={20} /></button>
          <span className="hidden text-sm text-muted md:block">Sri Balaji Polytechnic College</span>
          <div className="relative flex items-center gap-4">
            <button onClick={toggleBell} aria-label={`Notifications, ${notes.unread} unread`} className="relative">
              <Bell size={20} className="text-body" />
              {notes.unread > 0 && (
                <span className="absolute -right-2 -top-2 rounded-full bg-danger px-1.5 text-[10px] text-white">{notes.unread}</span>
              )}
            </button>
            <div className="text-right text-xs">
              <div className="font-semibold text-heading">{user?.name}</div>
              <div className="capitalize text-muted">{user?.role}</div>
            </div>
            {bell && (
              <div className="absolute right-0 top-11 z-50 max-h-96 w-80 overflow-y-auto rounded-card border border-border bg-white shadow-xl">
                {notes.notifications.length === 0 && <p className="p-4 text-sm text-muted">No notifications yet.</p>}
                {notes.notifications.map((n) => (
                  <button key={n.id} onClick={() => { setBell(false); if (n.link) navigate(n.link) }}
                    className="block w-full border-b border-border px-4 py-3 text-left hover:bg-gray-50">
                    <div className="text-sm font-medium text-heading">{n.title}</div>
                    <div className="text-xs text-body">{n.body}</div>
                    <div className="text-[11px] text-muted">{formatDateTime(n.created_at)}</div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </header>
        <main className="min-w-0 flex-1 p-4 md:p-6"><Outlet /></main>
      </div>
    </div>
  )
}
