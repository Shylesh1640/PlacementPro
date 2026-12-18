import { useState } from 'react'
import { api } from '../../lib/api'
import { formatDateTime, label, splitList } from '../../lib/utils'
import { Badge, Button, Card, CardTitle, Input, Select } from '../../components/ui'
import { Loaded, Notice, Page, Table, useAction, useLoad } from '../../components/common'

const TITLES: Record<string, string> = {
  profile_weights: 'Profile Score weights', readiness: 'Readiness weights and categories',
  assessment: 'Assessment criteria', proctoring: 'Proctoring rules and weightings', matching: 'Matching parameters',
}
const HELP: Record<string, string> = {
  ml_blend: 'Share of the model probability in the final score (0 to 1)',
  ready_min: 'Ready from this score', needs_improvement_min: 'Needs Improvement from this score',
  gap_threshold: 'Weak below this percentage', flag_points: 'Flag an attempt at this many points',
  debounce_seconds: 'Seconds a face problem must last', camera_required: 'Block the test if the camera is refused',
}

/** Edits a settings object by walking its structure; the server validates the same structure. */
function Fields({ value, onChange }: { value: any; onChange: (v: any) => void }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {Object.entries(value).map(([key, v]) => {
        const set = (next: unknown) => onChange({ ...value, [key]: next })
        const text = HELP[key] ?? label(key)
        if (Array.isArray(v)) {
          return <Input key={key} label={`${text} (comma separated)`} defaultValue={v.join(', ')} onBlur={(e) => set(splitList(e.target.value))} />
        }
        if (typeof v === 'object' && v !== null) {
          return (
            <fieldset key={key} className="rounded-btn border border-border p-3 sm:col-span-2">
              <legend className="px-1 text-xs font-semibold text-heading">{text}</legend>
              <Fields value={v} onChange={set} />
            </fieldset>
          )
        }
        if (typeof v === 'boolean') {
          return <label key={key} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v} onChange={(e) => set(e.target.checked)} /> {text}</label>
        }
        if (key === 'severity' || key === 'score_policy') {
          const choices = key === 'severity' ? ['low', 'medium', 'high'] : ['best', 'latest']
          return <Select key={key} label={text} value={v as string} onChange={(e) => set(e.target.value)} options={choices.map((c) => ({ value: c, label: label(c) }))} />
        }
        return <Input key={key} label={text} type="number" step="any" min={0} value={v as number}
          onChange={(e) => set(e.target.value === '' ? '' : Number(e.target.value))} />
      })}
    </div>
  )
}

function Section({ name, initial }: { name: string; initial: any }) {
  const [value, setValue] = useState(initial)
  const action = useAction()
  return (
    <Card>
      <CardTitle className="mb-3">{TITLES[name]}</CardTitle>
      <Notice error={action.error} message={action.message} />
      <Fields value={value} onChange={setValue} />
      <Button className="mt-3" loading={action.busy}
        onClick={() => action.run(() => api.put(`/admin/settings/${name}`, { value }), 'Saved and applied.')}>Save</Button>
    </Card>
  )
}

/** Asks what to remove and what to keep before anything is erased. */
function EraseData() {
  const state = useLoad('/admin/data/choices')
  const action = useAction()
  const [picked, setPicked] = useState<string[]>([])
  const [confirm, setConfirm] = useState('')
  const [password, setPassword] = useState('')
  const [result, setResult] = useState('')
  return (
    <Card className="border-red-200">
      <CardTitle className="mb-2 text-danger">Erase data</CardTitle>
      <p className="mb-3 text-sm text-body">
        Tick what to remove. Anything unticked is kept. Your admin account and the training videos are always kept.
        A copy of the database is saved in backend/data/backups first; resume files are not in that copy.
      </p>
      <Notice error={action.error} message={result} />
      <Loaded {...state}>{(d) => {
        const all: any[] = d.choices
        const toggle = (item: any, on: boolean) => {
          setResult('')
          if (on) setPicked([...new Set([...picked, item.key, ...item.needs])])
          else setPicked(picked.filter((k) => k !== item.key && !all.find((c) => c.key === k)?.needs.includes(item.key)))
        }
        const names = (ticked: boolean) => all.filter((c) => picked.includes(c.key) === ticked).map((c) => c.label)
        return (
          <form onSubmit={(e) => {
            e.preventDefault()
            if (!window.confirm(`Erase: ${names(true).join(', ')}?\n\nKeep: ${names(false).join(', ') || 'nothing else'}`)) return
            action.run(async () => {
              const r = await api.post('/admin/data/erase', { items: picked, confirm, password })
              setResult(`Erased: ${r.erased.join(', ')}. Backup: ${r.backup}`)
              setPicked([])
              setConfirm('')
              setPassword('')
              await state.reload()
            })
          }}>
            <div className="mb-2 flex gap-2">
              <Button type="button" size="sm" variant="secondary" onClick={() => setPicked(all.map((c) => c.key))}>Select all</Button>
              <Button type="button" size="sm" variant="secondary" onClick={() => setPicked([])}>Clear</Button>
            </div>
            <ul className="mb-4 divide-y divide-border rounded-btn border border-border">
              {all.map((c) => (
                <li key={c.key}>
                  <label className="flex cursor-pointer items-start gap-3 px-3 py-2">
                    <input type="checkbox" className="mt-1" checked={picked.includes(c.key)} onChange={(e) => toggle(c, e.target.checked)} />
                    <span className="flex-1">
                      <span className="block text-sm font-medium text-heading">{c.label}{c.count !== null && <span className="text-muted"> ({c.count})</span>}</span>
                      <span className="block text-xs text-muted">{c.detail}</span>
                    </span>
                    <Badge variant={picked.includes(c.key) ? 'danger' : 'success'}>{picked.includes(c.key) ? 'Remove' : 'Keep'}</Badge>
                  </label>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-48"><Input label="Type ERASE" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></div>
              <div className="w-56"><Input label="Your password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
              <Button type="submit" variant="danger" loading={action.busy} disabled={!picked.length || confirm !== 'ERASE' || !password}>
                Erase selected
              </Button>
            </div>
          </form>
        )
      }}</Loaded>
    </Card>
  )
}

/** Email (Gmail) and SMS status, a test for each, the on/off switches, and the log of every message. */
function DeliverySettings() {
  const state = useLoad('/admin/delivery')
  const action = useAction()
  const [to, setTo] = useState<Record<string, string>>({ email: '', sms: '' })
  const [sent, setSent] = useState('')
  const refresh = async () => { await state.reload() }
  const test = (channel: string) => action.run(async () => {
    setSent('')
    await api.post('/admin/delivery/test', { channel, to: to[channel] })
    setSent(`${channel === 'email' ? 'Test email' : 'Test SMS'} sent. Check the ${channel === 'email' ? 'inbox' : 'phone'}.`)
    await refresh()
  }).then(async (ok) => { if (!ok) await refresh() })
  const toggle = (channel: string, enabled: boolean) => action.run(async () => { await api.post('/admin/delivery/enable', { channel, enabled }); await refresh() })
  const color = (s: string) => s === 'sent' ? 'success' : s === 'failed' ? 'danger' : s === 'skipped' ? 'warning' : 'default'
  return (
    <Card>
      <CardTitle className="mb-2">Email and SMS notifications</CardTitle>
      <p className="mb-3 text-sm text-body">
        Interview details go to students by email and SMS. Passwords and keys are set in the server's .env file, never here.
        Send a test first: a channel can only be switched on after its test succeeds.
      </p>
      <Notice error={action.error} message={sent} />
      <Loaded {...state}>{(d) => (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            {(['email', 'sms'] as const).map((channel) => {
              const c = d.status[channel]
              return (
                <div key={channel} className="space-y-2 rounded-btn border border-border p-3">
                  <div className="flex items-center justify-between">
                    <b className="text-sm text-heading">{channel === 'email' ? 'Email (Gmail SMTP)' : 'SMS (Twilio)'}</b>
                    <Badge variant={c.configured ? 'success' : 'danger'}>{c.configured ? 'Configured' : 'Not configured'}</Badge>
                  </div>
                  {channel === 'email' && <p className="text-xs text-muted">Sender: {c.sender ?? 'not set'}{c.from_name && ` (${c.from_name})`}</p>}
                  {!c.configured && <p className="text-xs text-danger">
                    {channel === 'email' ? 'Set SMTP_HOST, SMTP_USER and SMTP_PASSWORD (a Gmail App Password) in .env, then restart.'
                      : 'Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM in .env, then restart.'}</p>}
                  <div className="flex items-end gap-2">
                    <Input label={channel === 'email' ? 'Send test to (email)' : 'Send test to (mobile)'} disabled={!c.configured}
                      value={to[channel]} onChange={(e) => setTo({ ...to, [channel]: e.target.value })} />
                    <Button variant="secondary" disabled={!c.configured || !to[channel]} loading={action.busy} onClick={() => test(channel)}>Send test</Button>
                  </div>
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={c.enabled} disabled={!c.tested && !c.enabled} onChange={(e) => toggle(channel, e.target.checked)} />
                    Send {channel === 'email' ? 'emails' : 'SMS'} to students and recruiters
                    {!c.tested && <span className="text-xs text-muted">(test first)</span>}
                  </label>
                </div>
              )
            })}
          </div>
          <h3 className="mb-2 mt-4 text-sm font-semibold text-heading">Recent messages</h3>
          <Table head={['When', 'Type', 'To', 'Channel', 'Status', 'Details', '']} empty="No messages yet."
            rows={d.log.map((m: any) => [formatDateTime(m.created_at), label(m.kind), <span>{m.name ?? ''}<br /><span className="text-xs text-muted">{m.recipient ?? '-'}</span></span>,
              m.channel.toUpperCase(), <Badge variant={color(m.status)}>{m.status}</Badge>,
              <span className="text-xs">{m.error ?? (m.sent_at ? `Sent ${formatDateTime(m.sent_at)}` : '')}</span>,
              (m.status === 'failed' || m.status === 'skipped') && m.kind !== 'password_reset'
                ? <Button size="sm" variant="secondary" onClick={() => action.run(async () => { await api.post(`/admin/delivery/${m.id}/retry`); await new Promise((r) => setTimeout(r, 1500)); await refresh() })}>Retry</Button> : ''])} />
        </>
      )}</Loaded>
    </Card>
  )
}

function DataTools() {
  const sample = useAction()
  const [added, setAdded] = useState('')
  return (
    <>
      <Card>
        <CardTitle className="mb-2">Sample companies and jobs</CardTitle>
        <p className="mb-3 text-sm text-body">Adds fictional companies with 2 to 3 active jobs each. Companies already there are skipped.</p>
        <Notice error={sample.error} message={added} />
        <Button variant="secondary" loading={sample.busy} onClick={() => sample.run(async () => {
          const r = await api.post('/admin/data/sample-companies')
          setAdded(r.companies ? `Added ${r.companies} companies and ${r.jobs} jobs.` : 'The sample companies are already there.')
        })}>Add sample companies</Button>
      </Card>
      <EraseData />
    </>
  )
}

export function Settings() {
  const state = useLoad('/admin/settings')
  return (
    <Page title="Settings" subtitle="Criteria, weightings and thresholds">
      <Loaded {...state}>{(d) => Object.keys(TITLES).map((name) => <Section key={name} name={name} initial={d[name]} />)}</Loaded>
      <DeliverySettings />
      <DataTools />
    </Page>
  )
}

const MATRIX = [
  ['Manage students, questions, settings', 'Yes', 'No', 'No'],
  ['Take assessments, own training and reports', 'No', 'Yes', 'No'],
  ['Company profile and job descriptions', 'Yes (reviews and maintains)', 'No', 'Own company, after verification'],
  ['Review proctoring alerts and approve placements', 'Yes', 'No', 'No'],
  ['Schedule interviews and record outcomes', 'Yes', 'View own', 'View own company'],
  ['Department reports', 'Yes', 'No', 'No'],
]

export function Permissions() {
  const state = useLoad('/admin/users')
  const action = useAction()
  return (
    <Page title="Permissions" subtitle="Role-based access, enforced by the server on every request">
      <Table head={['Capability', 'Admin', 'Student', 'Recruiter']} rows={MATRIX} empty="" />
      <Notice error={action.error} />
      <Loaded {...state}>{(d) => (
        <Table head={['Name', 'Email', 'Role', 'Status', 'Access']} empty="No users."
          rows={d.users.map((u: any) => [u.name, u.email, label(u.role),
            <Badge variant={u.status === 'active' ? 'success' : u.status === 'pending' ? 'warning' : 'danger'}>{u.status}</Badge>,
            u.role === 'admin' ? '-' : (
              <Button size="sm" variant={u.status === 'disabled' ? 'secondary' : 'danger'}
                onClick={() => action.run(async () => { await api.post(`/admin/users/${u.id}/status`, { status: u.status === 'disabled' ? 'active' : 'disabled' }); await state.reload() })}>
                {u.status === 'disabled' ? 'Enable' : 'Disable'}
              </Button>
            )])} />
      )}</Loaded>
    </Page>
  )
}
