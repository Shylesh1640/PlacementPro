import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { Button, Input } from '../components/ui'
import { Notice, useAction } from '../components/common'
import { Shell, useForm } from './auth'

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/
const strong = (p: string) => p.length >= 8 && /[A-Za-z]/.test(p) && /\d/.test(p)

/** Collect problems in the browser first; the server checks everything again. */
function useErrors() {
  const [errors, setErrors] = useState<Record<string, string>>({})
  return { errors, setErrors }
}

export function StudentSignup() {
  const { values, field } = useForm({ name: '', age: '', email: '', password: '', confirm_password: '' })
  const { errors, setErrors } = useErrors()
  const { busy, error, run } = useAction()
  const [done, setDone] = useState(false)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const found: Record<string, string> = {}
    if (!values.name.trim()) found.name = 'Enter your name.'
    const age = Number(values.age)
    if (!values.age) found.age = 'Enter your age.'
    else if (!Number.isInteger(age) || age < 15 || age > 60) found.age = 'Age must be a whole number from 15 to 60.'
    if (!values.email.trim()) found.email = 'Enter your email ID.'
    else if (!EMAIL.test(values.email.trim())) found.email = 'Enter a valid email address.'
    if (!values.password) found.password = 'Choose a password.'
    else if (!strong(values.password)) found.password = 'Use at least 8 characters with a letter and a number.'
    if (!values.confirm_password) found.confirm_password = 'Repeat the password.'
    else if (values.confirm_password !== values.password) found.confirm_password = 'The passwords do not match.'
    setErrors(found)
    if (Object.keys(found).length) return
    run(async () => {
      await api.post('/auth/register-student', { ...values, name: values.name.trim(), email: values.email.trim(), age })
      setDone(true)
    })
  }

  if (done) {
    return (
      <Shell title="Account created" subtitle="Your student account is ready">
        <Notice message="Registration successful. You can now sign in with your email and password." />
        <Link to="/login" className="block"><Button className="w-full">Go to sign in</Button></Link>
      </Shell>
    )
  }
  return (
    <Shell title="Create student account" subtitle="You will add your academic details after signing in">
      <Notice error={error} />
      <form className="space-y-3" onSubmit={submit} noValidate>
        <Input label="Name" required autoComplete="name" error={errors.name} {...field('name')} />
        <Input label="Age" required type="number" min={15} max={60} error={errors.age} {...field('age')} />
        <Input label="Email ID" required type="email" autoComplete="email" error={errors.email} {...field('email')} />
        <Input label="Password" required type="password" autoComplete="new-password" error={errors.password} {...field('password')} />
        <Input label="Confirm Password" required type="password" autoComplete="new-password" error={errors.confirm_password} {...field('confirm_password')} />
        <Button type="submit" loading={busy} className="w-full">Create account</Button>
      </form>
      <p className="mt-4 text-center text-xs text-muted">
        Already have an account? <Link to="/login" className="font-medium text-primary">Sign in</Link>
      </p>
    </Shell>
  )
}

export function ForgotPassword() {
  const [step, setStep] = useState<'email' | 'code' | 'done'>('email')
  const { values, field } = useForm({ email: '', code: '', new_password: '', confirm_password: '' })
  const { errors, setErrors } = useErrors()
  const { busy, error, message, run } = useAction()

  const send = (e: FormEvent) => {
    e.preventDefault()
    if (!EMAIL.test(values.email.trim())) return setErrors({ email: 'Enter a valid email address.' })
    setErrors({})
    run(async () => {
      await api.post('/auth/forgot-password', { email: values.email.trim() })
      setStep('code')
    }, 'If a student account with that email exists, a 6-digit code was sent to it. It expires in 10 minutes.')
  }

  const reset = (e: FormEvent) => {
    e.preventDefault()
    const found: Record<string, string> = {}
    if (!/^\d{6}$/.test(values.code.trim())) found.code = 'Enter the 6-digit code from the email.'
    if (!strong(values.new_password)) found.new_password = 'Use at least 8 characters with a letter and a number.'
    if (values.confirm_password !== values.new_password) found.confirm_password = 'The passwords do not match.'
    setErrors(found)
    if (Object.keys(found).length) return
    run(async () => {
      await api.post('/auth/reset-password', { ...values, email: values.email.trim(), code: values.code.trim() })
      setStep('done')
    })
  }

  if (step === 'done') {
    return (
      <Shell title="Password updated" subtitle="Your new password is ready to use">
        <Notice message="Your password was changed. Sign in with the new password." />
        <Link to="/login" className="block"><Button className="w-full">Go to sign in</Button></Link>
      </Shell>
    )
  }
  return (
    <Shell title="Forgot password" subtitle={step === 'email' ? 'We will email you a 6-digit code' : 'Enter the code and choose a new password'}>
      <Notice error={error} message={message} />
      {step === 'email' ? (
        <form className="space-y-3" onSubmit={send} noValidate>
          <Input label="Registered email ID" required type="email" autoComplete="email" error={errors.email} {...field('email')} />
          <Button type="submit" loading={busy} className="w-full">Send code</Button>
        </form>
      ) : (
        <form className="space-y-3" onSubmit={reset} noValidate>
          <Input label="6-digit code" required inputMode="numeric" maxLength={6} autoComplete="one-time-code" error={errors.code} {...field('code')} />
          <Input label="New password" required type="password" autoComplete="new-password" error={errors.new_password} {...field('new_password')} />
          <Input label="Confirm new password" required type="password" autoComplete="new-password" error={errors.confirm_password} {...field('confirm_password')} />
          <Button type="submit" loading={busy} className="w-full">Change password</Button>
          <button type="button" className="w-full text-xs text-primary" onClick={() => setStep('email')}>Send a new code</button>
        </form>
      )}
      <p className="mt-4 text-center text-xs"><Link to="/login" className="text-primary">Back to sign in</Link></p>
    </Shell>
  )
}

export function ForgotEmail() {
  const { values, field } = useForm({ name: '', phone: '', register_no: '' })
  const { errors, setErrors } = useErrors()
  const { busy, error, run } = useAction()
  const [result, setResult] = useState<{ found: boolean; email_hint?: string; message?: string } | null>(null)
  const help = useAction()
  const [sent, setSent] = useState('')

  const find = (e: FormEvent) => {
    e.preventDefault()
    const found: Record<string, string> = {}
    if (!values.name.trim()) found.name = 'Enter your full name.'
    if (!values.phone.trim()) found.phone = 'Enter your registered mobile number.'
    setErrors(found)
    if (Object.keys(found).length) return
    run(async () => setResult(await api.post('/auth/forgot-email', values)))
  }

  return (
    <Shell title="Forgot email ID" subtitle="Confirm who you are with details registered in your profile">
      <Notice error={error} />
      {result?.found ? (
        <div className="space-y-3">
          <Notice message={`Your email ID looks like: ${result.email_hint}`} />
          <p className="text-xs text-body">For your safety only part of the address is shown. It is the address you registered with.</p>
          <Link to="/login" className="block"><Button className="w-full">Go to sign in</Button></Link>
        </div>
      ) : (
        <>
          {result && <Notice error={result.message} />}
          <form className="space-y-3" onSubmit={find} noValidate>
            <Input label="Full name" required autoComplete="name" error={errors.name} {...field('name')} />
            <Input label="Registered mobile number" required inputMode="tel" placeholder="9876543210" error={errors.phone} {...field('phone')} />
            <Input label="Register number (if you have one)" {...field('register_no')} />
            <Button type="submit" loading={busy} className="w-full">Find my email ID</Button>
          </form>
          {result && !result.found && (
            <div className="mt-4 rounded-btn border border-border p-3">
              <p className="mb-2 text-xs text-body">Still stuck? The placement office can verify you and help.</p>
              <Notice error={help.error} message={sent} />
              <Button variant="secondary" size="sm" loading={help.busy} disabled={!!sent || !values.name || !values.phone}
                onClick={() => help.run(async () => setSent((await api.post('/auth/recovery-help', values)).message))}>
                Ask the placement office
              </Button>
            </div>
          )}
        </>
      )}
      <p className="mt-4 text-center text-xs"><Link to="/login" className="text-primary">Back to sign in</Link></p>
    </Shell>
  )
}
