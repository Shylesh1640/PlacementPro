import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, getToken, setToken } from './api'

export interface User {
  id: number
  name: string
  email: string
  role: 'admin' | 'student' | 'recruiter'
  status: string
  must_change_password: boolean
  onboarding_completed?: boolean
}

interface Session {
  user: User | null
  loading: boolean
  accept: (data: { token: string; user: User }) => void
  refresh: () => Promise<void>
  signOut: () => void
}

const AuthContext = createContext<Session>(null as unknown as Session)
export const useAuth = () => useContext(AuthContext)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(() => !!getToken())

  const refresh = useCallback(async () => {
    try {
      setUser((await api.get('/auth/me')).user)
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (getToken()) refresh()
  }, [refresh])

  const accept = useCallback((data: { token: string; user: User }) => {
    setToken(data.token)
    setUser(data.user)
  }, [])

  const signOut = useCallback(() => {
    setToken(null)
    setUser(null)
  }, [])

  return <AuthContext.Provider value={{ user, loading, accept, refresh, signOut }}>{children}</AuthContext.Provider>
}
