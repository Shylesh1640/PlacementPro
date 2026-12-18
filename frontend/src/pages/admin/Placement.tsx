import { useState } from 'react'
import { api } from '../../lib/api'
import { formatDateTime, readinessVariant } from '../../lib/utils'
import { Badge, Button, Card, CardTitle, Input, Modal, Select, Textarea } from '../../components/ui'
import { Chips, Empty, Loaded, Notice, Page, Table, useAction, useLoad } from '../../components/common'
import { CompanyForm, JobForm } from '../../components/forms'
import { useForm } from '../auth'

export function Recruiters() {
  const state = useLoad('/admin/recruiters')
  const action = useAction()
  const decide = (id: number, verdict: string) =>
    action.run(async () => { await api.post(`/admin/recruiters/${id}/${verdict}`); await state.reload() })
  return (
    <Page title="Recruiter verification">
      <Notice error={action.error} />
      <Loaded {...state}>{(d) => (
        <Table head={['Name', 'Company', 'Email', 'Phone', 'Registered', 'Status', 'Decision']} empty="No recruiter registrations yet."
          rows={d.recruiters.map((r: any) => [r.name, r.company_name, r.email, r.phone || '-', formatDateTime(r.created_at),
            <Badge variant={r.verification_status === 'approved' ? 'success' : r.verification_status === 'rejected' ? 'danger' : 'warning'}>{r.verification_status}</Badge>,
            <span className="flex gap-2">
              {r.verification_status !== 'approved' && <Button size="sm" onClick={() => decide(r.id, 'approve')}>Approve</Button>}
              {r.verification_status !== 'rejected' && <Button size="sm" variant="danger" onClick={() => decide(r.id, 'reject')}>Reject</Button>}
            </span>])} />
      )}</Loaded>
    </Page>
  )
}

export function Jobs() {
  const companies = useLoad('/admin/companies')
  const jobs = useLoad('/admin/jobs')
  const [company, setCompany] = useState<any>(null)
  const [job, setJob] = useState<any>(null)
  const action = useAction()
  const act = (fn: () => Promise<unknown>) => action.run(async () => { await fn(); await jobs.reload(); await companies.reload() })
  return (
    <Page title="Companies and job descriptions" actions={<>
      <Button variant="secondary" onClick={() => setCompany({})}>Add company</Button>
      <Button disabled={!companies.data?.companies.length} onClick={() => setJob({})}>Add job</Button>
    </>}>
      <Notice error={action.error} />
      <Loaded {...jobs}>{(d) => (
        <Table head={['Job', 'Company', 'Required skills', 'Criteria', 'Eligible', 'Status', 'Actions']} empty="No job descriptions yet."
          rows={d.jobs.map((j: any) => [j.title, j.company_name, <Chips variant="plain" items={j.required_skills} />,
            <span className="text-xs">Readiness ≥ {j.min_readiness}, CGPA ≥ {j.min_cgpa}, backlogs ≤ {j.max_backlogs}<br />{j.eligible_departments.join(', ') || 'All departments'}</span>,
            j.eligible_count,
            <Badge variant={j.status === 'active' ? 'success' : j.status === 'closed' ? 'default' : 'warning'}>{j.status}</Badge>,
            <span className="flex flex-wrap gap-1">
              {j.status !== 'active' && <Button size="sm" onClick={() => act(() => api.post(`/admin/jobs/${j.id}/status`, { status: 'active' }))}>Activate</Button>}
              {j.status === 'active' && <Button size="sm" variant="secondary" onClick={() => act(() => api.post(`/admin/jobs/${j.id}/status`, { status: 'closed' }))}>Close</Button>}
              <Button size="sm" variant="ghost" onClick={() => setJob(j)}>Edit</Button>
              <Button size="sm" variant="ghost" onClick={() => window.confirm(`Delete ${j.title}?`) && act(() => api.del(`/admin/jobs/${j.id}`))}>Delete</Button>
            </span>])} />
      )}</Loaded>
      <h2 className="font-semibold text-heading">Companies</h2>
      <Loaded {...companies}>{(d) => (
        <Table head={['Company', 'Industry', 'Location', 'Jobs', '']} empty="No companies yet."
          rows={d.companies.map((c: any) => [c.name, c.industry || '-', c.location || '-', c.job_count,
            <span className="flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => setCompany(c)}>Edit</Button>
              <Button size="sm" variant="ghost" onClick={() => window.confirm(`Delete ${c.name} and its jobs?`) && act(() => api.del(`/admin/companies/${c.id}`))}>Delete</Button>
            </span>])} />
      )}</Loaded>
      <Modal open={!!company} onClose={() => setCompany(null)} title="Company" size="xl">
        <CompanyForm company={company?.id ? company : undefined} onSave={async (v) => {
          if (company.id) await api.put(`/admin/companies/${company.id}`, v)
          else await api.post('/admin/companies', v)
          setCompany(null)
          await companies.reload()
        }} />
      </Modal>
      <Modal open={!!job} onClose={() => setJob(null)} title="Job description" size="xl">
        <JobForm job={job?.id ? job : undefined} companies={companies.data?.companies} onSave={async (v) => {
          if (job.id) await api.put(`/admin/jobs/${job.id}`, v)
          else await api.post('/admin/jobs', v)
          setJob(null)
          await jobs.reload()
          await companies.reload()
        }} />
      </Modal>
    </Page>
  )
}

const CONNECTION: Record<string, { text: string; variant: 'success' | 'warning' | 'danger' | 'default' }> = {
  requested: { text: 'Awaiting recruiter', variant: 'warning' },
  accepted: { text: 'Accepted by recruiter', variant: 'success' },
  rejected: { text: 'Rejected by recruiter', variant: 'danger' },
  none: { text: 'Not sent', variant: 'default' },
}

function ConnectionBadge({ status }: { status: string }) {
  const c = CONNECTION[status] ?? CONNECTION.none
  return <Badge variant={c.variant}>{c.text}</Badge>
}

export function Approvals() {
  const [status, setStatus] = useState('pending')
  const state = useLoad(`/admin/matches?status=${status}`)
  const [notes, setNotes] = useState<Record<number, string>>({})
  const action = useAction()
  const decide = (id: number, verdict: string) => action.run(async () => {
    await api.post(`/admin/matches/${id}/${verdict}`, { note: notes[id] ?? '' })
    await state.reload()
  })
  return (
    <Page title="Placement review and approval" subtitle="Readiness, eligibility and match evidence"
      actions={<>
        <div className="w-40"><Select value={status} onChange={(e) => setStatus(e.target.value)}
          options={[{ value: 'pending', label: 'Awaiting review' }, { value: 'approved', label: 'Approved' }, { value: 'rejected', label: 'Not approved' }]} /></div>
        <Button variant="secondary" loading={action.busy} onClick={() => action.run(async () => { await api.post('/admin/matching/run'); await state.reload() }, 'Matching refreshed.')}>Run matching</Button>
      </>}>
      <Notice error={action.error} message={action.message} />
      <Loaded {...state}>{(d) => d.matches.length === 0 ? <Empty>Nothing in this list.</Empty> : d.matches.map((m: any) => (
        <Card key={m.id}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <CardTitle>{m.name} → {m.title}, {m.company_name}</CardTitle>
              <p className="text-sm text-muted">{m.register_no} · {m.department} · CGPA {m.cgpa}</p>
            </div>
            <div className="flex items-center gap-2">
              {m.approval_status === 'approved' && <ConnectionBadge status={m.connection_status} />}
              <span className="text-2xl font-bold text-primary">{m.match_score ?? '-'}%</span>
            </div>
          </div>
          <div className="mt-3 grid gap-3 text-sm md:grid-cols-3">
            <div>
              <p className="mb-1 text-xs font-medium text-muted">Readiness</p>
              {m.readiness ? <Badge variant={readinessVariant(m.readiness.category)}>{m.readiness.final_score} · {m.readiness.category}</Badge> : 'Not available'}
              <p className="mt-1 text-xs text-muted">Text similarity {m.similarity ?? '-'}% · skill overlap {m.skill_overlap ?? '-'}%</p>
            </div>
            <div>
              <p className="mb-1 text-xs font-medium text-muted">Eligibility</p>
              {m.eligibility_reasons.map((c: any) => <p key={c.name} className={c.passed ? 'text-body' : 'text-danger'}>{c.passed ? '✓' : '✗'} {c.name}: {c.detail}</p>)}
            </div>
            <div>
              <p className="mb-1 text-xs font-medium text-muted">Matched skills</p><Chips variant="good" items={m.matched_skills} />
              <p className="mb-1 mt-2 text-xs font-medium text-muted">Missing skills</p><Chips variant="bad" items={m.missing_skills} />
            </div>
          </div>
          {m.approval_status === 'pending' ? (
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <div className="min-w-60 flex-1"><Input placeholder="Note to the student (optional)" value={notes[m.id] ?? ''} onChange={(e) => setNotes({ ...notes, [m.id]: e.target.value })} /></div>
              <Button onClick={() => decide(m.id, 'approve')}>Approve</Button>
              <Button variant="danger" onClick={() => decide(m.id, 'reject')}>Not approved</Button>
            </div>
          ) : (
            <div className="mt-3 space-y-2">
              <p className="text-xs text-muted">Reviewed {m.reviewed_at && formatDateTime(m.reviewed_at)}. {m.review_note}</p>
              {m.approval_status === 'approved' && (
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span>Recruiter response: <b>{CONNECTION[m.connection_status]?.text ?? m.connection_status}</b></span>
                  {m.connection_note && <span className="text-muted">“{m.connection_note}”</span>}
                  {(m.connection_status === 'rejected' || m.connection_status === 'requested') && (
                    <Button size="sm" variant="secondary" onClick={() => action.run(async () => { await api.post(`/admin/matches/${m.id}/resend`); await state.reload() }, 'Request sent again.')}>
                      Send request again
                    </Button>
                  )}
                </div>
              )}
            </div>
          )}
        </Card>
      ))}</Loaded>
    </Page>
  )
}

function ScheduleForm({ interview, connected, onDone }: { interview?: any; connected: any[]; onDone: () => void }) {
  const { values, field } = useForm({
    match_id: interview?.match_id ?? connected[0]?.match_id ?? '', round: interview?.round ?? 'Technical round',
    date: interview?.date ?? '', time: interview?.time ?? '', mode: interview?.mode ?? 'Online', venue: interview?.venue ?? '',
    instructions: interview?.instructions ?? '',
  })
  const { busy, error, run } = useAction()
  return (
    <form className="space-y-3" onSubmit={(e) => {
      e.preventDefault()
      run(async () => {
        if (interview) await api.put(`/admin/interviews/${interview.id}`, values)
        else await api.post('/admin/interviews', values)
        onDone()
      })
    }}>
      <Notice error={error} />
      {!interview && <Select label="Connected student" required {...field('match_id')}
        options={connected.map((c) => ({ value: c.match_id, label: `${c.name} (${c.register_no}) · ${c.role}, ${c.company_name}` }))} />}
      <Input label="Round" required {...field('round')} />
      <div className="grid grid-cols-2 gap-3">
        <Input label="Date" type="date" required {...field('date')} />
        <Input label="Time" type="time" required {...field('time')} />
      </div>
      <Select label="Mode" {...field('mode')} options={['Online', 'Offline', 'Telephonic'].map((m) => ({ value: m, label: m }))} />
      <Input label="Venue or meeting link" {...field('venue')} />
      <Textarea label="Instructions for the student (optional)" rows={3} {...field('instructions')} />
      <p className="text-xs text-muted">The student is sent these details automatically by email and SMS.</p>
      <Button type="submit" loading={busy}>{interview ? 'Reschedule' : 'Schedule and notify'}</Button>
    </form>
  )
}

const NEXT: Record<string, string[]> = { Scheduled: ['Completed', 'Withdrawn'], Completed: ['Selected', 'Rejected', 'Withdrawn'] }

export function Interviews() {
  const state = useLoad('/admin/interviews')
  const [form, setForm] = useState<any>(null)
  const action = useAction()
  const move = (id: number, status: string) => {
    const outcome = status === 'Completed' ? '' : window.prompt(`Outcome note for "${status}" (optional)`)
    if (outcome === null) return
    action.run(async () => { await api.post(`/admin/interviews/${id}/status`, { status, outcome }); await state.reload() })
  }
  return (
    <Page title="Interviews and placement tracking" subtitle="Scheduled → Completed → Selected / Rejected / Withdrawn"
      actions={<Button disabled={!state.data?.connected.length} onClick={() => setForm({})}>Schedule interview</Button>}>
      <Notice error={action.error} />
      <Loaded {...state}>{(d) => (
        <>
          {d.connected.length === 0 && <p className="text-sm text-muted">Approve a match first: only connected students can be scheduled.</p>}
          <Table head={['Student', 'Company', 'Role', 'Round', 'When', 'Mode', 'Status', 'Outcome', 'Actions']} empty="No interviews yet."
            rows={d.interviews.map((i: any) => [i.name, i.company_name, i.role, i.round, formatDateTime(`${i.date}T${i.time}`), i.mode,
              <Badge variant={i.status === 'Selected' ? 'success' : i.status === 'Rejected' ? 'danger' : 'primary'}>{i.status}</Badge>,
              i.outcome || '-',
              <span className="flex flex-wrap gap-1">
                {(NEXT[i.status] ?? []).map((s) => <Button key={s} size="sm" variant="secondary" onClick={() => move(i.id, s)}>{s}</Button>)}
                {i.status === 'Scheduled' && <Button size="sm" variant="ghost" onClick={() => setForm(i)}>Edit</Button>}
              </span>])} />
          <Modal open={!!form} onClose={() => setForm(null)} title="Interview" size="lg">
            <ScheduleForm interview={form?.id ? form : undefined} connected={d.connected} onDone={() => { setForm(null); state.reload() }} />
          </Modal>
        </>
      )}</Loaded>
    </Page>
  )
}
