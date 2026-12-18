import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, download } from '../../lib/api'
import { label, readinessVariant } from '../../lib/utils'
import { Badge, Button, Card, CardTitle, Input, Modal, ProgressBar } from '../../components/ui'
import { Loaded, Notice, Page, Table, useAction, useLoad } from '../../components/common'
import { useForm } from '../auth'

const FIELDS: [string, string, Record<string, any>][] = [
  ['name', 'Full name', {}], ['register_no', 'Register number', {}], ['department', 'Department', {}],
  ['semester', 'Semester', { type: 'number', min: 1, max: 10 }], ['cgpa', 'CGPA (out of 10)', { type: 'number', min: 0, max: 10, step: '0.01' }],
  ['tenth_pct', '10th %', { type: 'number', min: 0, max: 100, step: '0.01' }],
  ['twelfth_pct', '12th / Diploma %', { type: 'number', min: 0, max: 100, step: '0.01' }],
  ['backlogs', 'Active backlogs', { type: 'number', min: 0 }], ['phone', 'Mobile number (for SMS alerts)', {}],
  ['age', 'Age (optional)', { type: 'number', min: 15, max: 60 }],
]

function StudentForm({ initial, onDone }: { initial?: any; onDone: () => void }) {
  const { values, field } = useForm<Record<string, any>>(initial ?? { backlogs: 0 })
  const { busy, error, run } = useAction()
  return (
    <form className="max-h-[70vh] space-y-3 overflow-y-auto pr-1" onSubmit={(e) => {
      e.preventDefault()
      run(async () => {
        if (initial) await api.put(`/admin/students/${initial.id}`, values)
        else await api.post('/admin/students', values)
        onDone()
      })
    }}>
      <Notice error={error} />
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS.map(([key, text, props]) => (
          <Input key={key} label={text} required={key !== 'phone' && key !== 'age'} {...props} {...field(key)} />
        ))}
        {!initial && <>
          <Input label="Email" type="email" required {...field('email')} />
          <Input label="Temporary password" required {...field('password')} />
        </>}
      </div>
      <Button type="submit" loading={busy}>{initial ? 'Save changes' : 'Create student'}</Button>
    </form>
  )
}

interface ImportResult {
  total: number
  created: number
  failed: { row: number; name: string; email: string; errors: string[] }[]
  warnings: string[]
}

/** CSV import: a real button opens the file dialog, then the server's validation is shown row by row. */
function CsvImport({ onDone }: { onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const { busy, error, run } = useAction()
  const [fileName, setFileName] = useState('')
  const [result, setResult] = useState<ImportResult | null>(null)
  const template = useAction()

  const choose = (file?: File) => {
    if (!file) return
    setFileName(file.name)
    setResult(null)
    if (!file.name.toLowerCase().endsWith('.csv')) return run(async () => { throw new Error('The file must be a .csv file.') })
    if (file.size > 1024 * 1024) return run(async () => { throw new Error('The CSV is larger than 1 MB.') })
    run(async () => { setResult(await api.upload('/admin/students/csv', file)); onDone() })
  }

  return (
    <>
      {/* Not display:none: that blocks keyboard use in some browsers. The input is kept off-screen instead. */}
      <input ref={input} type="file" accept=".csv,text/csv" className="sr-only" tabIndex={-1} aria-label="Choose CSV file"
        onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; choose(file) }} />
      <Button variant="secondary" loading={busy} onClick={() => input.current?.click()}>Import CSV</Button>
      <Modal open={!!(result || error)} onClose={() => { setResult(null); run(async () => undefined) }} title={`Import summary${fileName ? `: ${fileName}` : ''}`} size="xl">
        <div className="max-h-[70vh] space-y-3 overflow-y-auto pr-1">
          <Notice error={error} />
          {result && (
            <>
              <div className="grid grid-cols-3 gap-3 text-center">
                <div className="rounded-btn bg-gray-50 p-3"><p className="text-2xl font-bold text-heading">{result.total}</p><p className="text-xs text-muted">Rows read</p></div>
                <div className="rounded-btn bg-success-light p-3"><p className="text-2xl font-bold text-success">{result.created}</p><p className="text-xs text-muted">Imported</p></div>
                <div className="rounded-btn bg-red-50 p-3"><p className="text-2xl font-bold text-danger">{result.failed.length}</p><p className="text-xs text-muted">Failed</p></div>
              </div>
              {result.warnings.map((w) => <p key={w} className="text-sm text-amber-700">{w}</p>)}
              {result.failed.length > 0 && (
                <Table head={['Row', 'Student', 'Why it failed']} empty=""
                  rows={result.failed.map((f) => [f.row, <span>{f.name || '-'}<br /><span className="text-xs text-muted">{f.email}</span></span>,
                    <ul className="list-disc pl-4 text-danger">{f.errors.map((m) => <li key={m}>{m}</li>)}</ul>])} />
              )}
              {result.failed.length > 0 && <p className="text-xs text-muted">Fix the failed rows and import the file again. Students already imported are skipped as duplicates.</p>}
            </>
          )}
          <div className="flex justify-end"><Button onClick={() => { setResult(null); run(async () => undefined) }}>Close</Button></div>
        </div>
      </Modal>
      <Button variant="ghost" loading={template.busy} onClick={() => template.run(() => download('/admin/students/csv-template', 'students-template.csv'))}>
        Download template
      </Button>
    </>
  )
}

export function Students() {
  const state = useLoad('/admin/students')
  const [adding, setAdding] = useState(false)
  const [search, setSearch] = useState('')
  const report = useAction()
  const [downloading, setDownloading] = useState<number | null>(null)
  return (
    <Page title="Students" actions={<>
      <CsvImport onDone={state.reload} />
      <Button onClick={() => setAdding(true)}>Add student</Button>
    </>}>
      <p className="text-xs text-muted">
        CSV columns: name, email, register_no, department, semester, cgpa, tenth_pct, twelfth_pct, password (required);
        backlogs, phone, age (optional). Use Download template for an example.
      </p>
      <Notice error={report.error} />
      <Input placeholder="Search by name, register number or department" value={search} onChange={(e) => setSearch(e.target.value)} />
      <Loaded {...state}>{(d) => (
        <Table head={['Register no', 'Name', 'Department', 'CGPA', 'Onboarding', 'Readiness', 'Status', 'Report']}
          empty="No students yet. Add one, import a CSV, or students can create their own account."
          rows={d.students.filter((s: any) => `${s.name} ${s.register_no ?? ''} ${s.department ?? ''}`.toLowerCase().includes(search.toLowerCase()))
            .map((s: any) => [s.register_no ?? <span className="text-muted">Not entered</span>,
              <span><Link className="font-medium text-primary" to={`/admin/students/${s.id}`}>{s.name}</Link>
                {s.self_registered ? <Badge variant="info" className="ml-2">Self-registered</Badge> : null}</span>,
              s.department ?? '-', s.cgpa ?? '-',
              <Badge variant={s.onboarding_completed ? 'success' : 'warning'}>{s.onboarding_completed ? 'Done' : 'Pending'}</Badge>,
              s.category ? <Badge variant={readinessVariant(s.category)}>{s.score} · {s.category}</Badge> : '-', s.status,
              <Button size="sm" variant="secondary" loading={downloading === s.id}
                aria-label={`Download report for ${s.name}`}
                onClick={async () => {
                  setDownloading(s.id)
                  await report.run(() => download(`/admin/students/${s.id}/report.pdf`, `report-${s.register_no ?? `student-${s.id}`}.pdf`))
                  setDownloading(null)
                }}>Download PDF</Button>])} />
      )}</Loaded>
      <Modal open={adding} onClose={() => setAdding(false)} title="Add student" size="xl">
        <StudentForm onDone={() => { setAdding(false); state.reload() }} />
      </Modal>
    </Page>
  )
}

export function StudentDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const state = useLoad(`/admin/students/${id}`)
  const [editing, setEditing] = useState(false)
  const [password, setPassword] = useState('')
  const action = useAction()
  const get = (path: string, name: string) => action.run(() => download(`/admin/students/${id}/${path}`, name))
  return (
    <Loaded {...state}>{(d) => (
      <Page title={d.profile.name} subtitle={`${d.profile.register_no} · ${d.profile.department} · semester ${d.profile.semester}`}
        actions={<>
          <Button variant="secondary" onClick={() => get('profile-score.pdf', `profile-score-${d.profile.register_no}.pdf`)}>Profile Score PDF</Button>
          <Button variant="secondary" onClick={() => get('report.pdf', `report-${d.profile.register_no}.pdf`)}>Student report PDF</Button>
          {d.onboarding.resume_name && <Button variant="secondary" onClick={() => get('resume', d.onboarding.resume_name)}>Resume</Button>}
          <Button onClick={() => setEditing(true)}>Edit</Button>
        </>}>
        <Notice error={action.error} message={action.message} />
        <div className="grid gap-4 lg:grid-cols-3">
          <Card>
            <CardTitle>Academics</CardTitle>
            <p className="mt-2 text-sm text-body">{d.profile.email}<br />CGPA {d.profile.cgpa} · 10th {d.profile.tenth_pct}% · 12th {d.profile.twelfth_pct}%<br />Backlogs {d.profile.backlogs}</p>
          </Card>
          <Card>
            <CardTitle>Readiness</CardTitle>
            {d.readiness ? <p className="mt-2 text-sm"><span className="text-3xl font-bold">{d.readiness.final_score}</span>{' '}
              <Badge variant={readinessVariant(d.readiness.category)}>{d.readiness.category}</Badge></p>
              : <p className="mt-2 text-sm text-muted">Not yet available.</p>}
            <p className="mt-2 text-sm text-body">Profile Score {d.profile_score.score} / 100</p>
          </Card>
          <Card>
            <CardTitle>Placement information</CardTitle>
            <p className="mt-2 text-sm text-body">
              Skills: {d.onboarding.skills.join(', ') || '-'}<br />
              Projects: {d.onboarding.projects.map((x: any) => x.title).join(', ') || '-'}<br />
              Internships: {d.onboarding.internships.map((x: any) => x.company).join(', ') || '-'}<br />
              Certifications: {d.onboarding.certifications.map((x: any) => x.name).join(', ') || '-'}
            </p>
          </Card>
        </div>
        <Card>
          <CardTitle className="mb-2">Profile Score breakdown</CardTitle>
          <div className="grid gap-2 md:grid-cols-2">
            {d.profile_score.breakdown.map((b: any) => <ProgressBar key={b.key} value={b.ratio * 100} label={`${b.label}: ${b.points} / ${b.max_points}`} />)}
          </div>
        </Card>
        <Table head={['Assessment', 'Attempt', 'Score', 'Status', 'Proctoring alerts']} empty="No attempts yet."
          rows={d.attempts.map((a: any) => [label(a.category), a.attempt_no, a.score === null ? '-' : `${a.score}%`, a.status,
            a.alerts ? <Link className="text-danger" to={`/admin/proctoring?attempt=${a.id}`}>{a.alerts} event(s)</Link> : 0])} />
        <Table head={['Category', 'Weak topic', 'Score']} empty="No weak areas recorded."
          rows={d.skill_gaps.filter((g: any) => g.is_weak).map((g: any) => [label(g.category), g.topic || 'Overall', `${g.score}%`])} />
        <Card>
          <CardTitle className="mb-2">Account</CardTitle>
          <div className="flex flex-wrap items-end gap-2">
            <div className="w-64"><Input label="New temporary password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
            <Button variant="secondary" disabled={!password}
              onClick={() => action.run(async () => { await api.post(`/admin/users/${id}/reset-password`, { password }); setPassword('') }, 'Password reset. The student must change it at next sign in.')}>
              Reset password
            </Button>
            <Button variant="danger" onClick={() => {
              if (window.confirm(`Permanently delete ${d.profile.name} and all their records?`)) {
                action.run(async () => { await api.del(`/admin/students/${id}`); navigate('/admin/students') })
              }
            }}>Delete student</Button>
          </div>
        </Card>
        <Modal open={editing} onClose={() => setEditing(false)} title="Edit student" size="xl">
          <StudentForm initial={d.profile} onDone={() => { setEditing(false); state.reload() }} />
        </Modal>
      </Page>
    )}</Loaded>
  )
}
