import { useState } from 'react'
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
  ['backlogs', 'Active backlogs', { type: 'number', min: 0 }], ['phone', 'Phone', {}],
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
          <Input key={key} label={text} required={key !== 'phone'} {...props} {...field(key)} />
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

export function Students() {
  const state = useLoad('/admin/students')
  const [adding, setAdding] = useState(false)
  const [search, setSearch] = useState('')
  const csv = useAction()
  const [csvResult, setCsvResult] = useState<any>(null)
  return (
    <Page title="Students" actions={<>
      <label className="cursor-pointer rounded-btn border border-border bg-white px-4 py-2 text-sm text-body">
        Import CSV
        <input type="file" accept=".csv" className="hidden" onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) csv.run(async () => { setCsvResult(await api.upload('/admin/students/csv', file)); await state.reload() })
        }} />
      </label>
      <Button onClick={() => setAdding(true)}>Add student</Button>
    </>}>
      <p className="text-xs text-muted">
        CSV columns: name, email, register_no, department, semester, cgpa, tenth_pct, twelfth_pct, backlogs, phone, password
      </p>
      <Notice error={csv.error} />
      {csvResult && <Notice message={`Created ${csvResult.created} student(s).`} />}
      {csvResult?.errors.length > 0 && <Notice error={csvResult.errors.slice(0, 10).join(' · ')} />}
      <Input placeholder="Search by name, register number or department" value={search} onChange={(e) => setSearch(e.target.value)} />
      <Loaded {...state}>{(d) => (
        <Table head={['Register no', 'Name', 'Department', 'CGPA', 'Onboarding', 'Readiness', 'Status']}
          empty="No students yet. Add one or import a CSV."
          rows={d.students.filter((s: any) => `${s.name} ${s.register_no} ${s.department}`.toLowerCase().includes(search.toLowerCase()))
            .map((s: any) => [s.register_no,
              <Link className="font-medium text-primary" to={`/admin/students/${s.id}`}>{s.name}</Link>, s.department, s.cgpa,
              <Badge variant={s.onboarding_completed ? 'success' : 'warning'}>{s.onboarding_completed ? 'Done' : 'Pending'}</Badge>,
              s.category ? <Badge variant={readinessVariant(s.category)}>{s.score} · {s.category}</Badge> : '-', s.status])} />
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
