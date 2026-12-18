import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { GraduationCap } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { cn } from '../lib/utils'
import { Button, Card, Input } from '../components/ui'
import { Notice, useAction } from '../components/common'

export function Shell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-md">
        <div className="mb-5 text-center">
          <GraduationCap size={32} className="mx-auto text-primary" />
          <h1 className="mt-2 text-xl font-bold text-heading">{title}</h1>
          <p className="text-sm text-body">{subtitle}</p>
        </div>
        {children}
      </Card>
    </div>
  )
}

/** Controlled form state: `field('email')` returns value/onChange props. */
export function useForm<T extends Record<string, any>>(initial: T) {
  const [values, setValues] = useState<T>(initial)
  const field = (name: keyof T) => ({
    value: values[name] ?? '',
    onChange: (e: { target: { value: string } }) => setValues((v) => ({ ...v, [name]: e.target.value })),
  })
  return { values, setValues, field }
}

const ROLES = [['student', 'Student'], ['admin', 'Admin / Placement Officer'], ['recruiter', 'Recruiter']]

export function Login() {
  const { accept } = useAuth()
  const [role, setRole] = useState('student')
  const { values, field } = useForm({ email: '', password: '' })
  const { busy, error, run } = useAction()

  const submit = (e: FormEvent) => {
    e.preventDefault()
    run(async () => accept(await api.post('/auth/login', { ...values, role })))
  }

  return (
    <Shell title="Student Placement Readiness" subtitle="Select your role and sign in">
      <div className="mb-4 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Role">
        {ROLES.map(([value, text]) => (
          <button key={value} type="button" role="radio" aria-checked={role === value} onClick={() => setRole(value)}
            className={cn('rounded-btn border px-2 py-2 text-xs font-medium',
              role === value ? 'border-primary bg-primary-tint text-primary' : 'border-border text-body')}>
            {text}
          </button>
        ))}
      </div>
      <Notice error={error} />
      <form onSubmit={submit} className="space-y-3">
        <Input label="Email" type="email" autoComplete="username" required {...field('email')} />
        <Input label="Password" type="password" autoComplete="current-password" required {...field('password')} />
        <Button type="submit" loading={busy} className="w-full">Sign in</Button>
      </form>
      {role === 'student' && (
        <div className="mt-4 flex flex-wrap justify-between gap-2 text-xs">
          <Link to="/forgot-email" className="font-medium text-primary">Forgot email ID?</Link>
          <Link to="/forgot-password" className="font-medium text-primary">Forgot password?</Link>
        </div>
      )}
      <p className="mt-4 text-center text-xs text-muted">
        {role === 'recruiter'
          ? <>New recruiter? <Link to="/register" className="font-medium text-primary">Register your company</Link></>
          : role === 'student' ? <>New student? <Link to="/signup" className="font-medium text-primary">Create account</Link></>
            : 'Administrator access only.'}
      </p>
    </Shell>
  )
}

export function RegisterRecruiter() {
  const { accept } = useAuth()
  const { values, field } = useForm({ name: '', company_name: '', designation: '', phone: '', email: '', password: '' })
  const { busy, error, run } = useAction()
  return (
    <Shell title="Recruiter registration" subtitle="The placement office verifies every account">
      <Notice error={error} />
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault()
        run(async () => accept(await api.post('/auth/register-recruiter', values)))
      }}>
        <Input label="Your name" required {...field('name')} />
        <Input label="Company name" required {...field('company_name')} />
        <Input label="Designation" {...field('designation')} />
        <Input label="Phone" {...field('phone')} />
        <Input label="Work email" type="email" required {...field('email')} />
        <Input label="Password (8+ characters, a letter and a number)" type="password" required {...field('password')} />
        <Button type="submit" loading={busy} className="w-full">Register</Button>
      </form>
      <p className="mt-4 text-center text-xs"><Link to="/login" className="text-primary">Back to sign in</Link></p>
    </Shell>
  )
}

export function ChangePassword() {
  const { accept, signOut } = useAuth()
  const { values, field } = useForm({ current_password: '', new_password: '', confirm: '' })
  const { busy, error, run } = useAction()
  return (
    <Shell title="Set a new password" subtitle="Your temporary password must be changed before you continue">
      <Notice error={error} />
      <form className="space-y-3" onSubmit={(e) => {
        e.preventDefault()
        run(async () => {
          if (values.new_password !== values.confirm) throw new Error('The new passwords do not match.')
          accept(await api.post('/auth/change-password', values))
        })
      }}>
        <Input label="Temporary password" type="password" required {...field('current_password')} />
        <Input label="New password" type="password" required {...field('new_password')} />
        <Input label="Repeat new password" type="password" required {...field('confirm')} />
        <Button type="submit" loading={busy} className="w-full">Change password</Button>
      </form>
      <button onClick={signOut} className="mt-4 w-full text-xs text-muted">Sign out</button>
    </Shell>
  )
}
