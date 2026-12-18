import { useEffect, useState } from 'react'
import { api, download } from '../lib/api'
import { useAuth } from '../lib/auth'
import { formatDateTime, readinessVariant } from '../lib/utils'
import { Badge, Button, Card, CardTitle, Input, Modal, Select, StatCard, Textarea } from '../components/ui'
import { Chips, Empty, Loaded, Notice, Page, Table, useAction, useLoad } from '../components/common'
import { useForm } from './auth'
import { CompanyForm, JobForm } from '../components/forms'
import { Briefcase, Calendar, UserPlus, Users } from 'lucide-react'

export function AwaitingVerification() {
  const { user, refresh, signOut } = useAuth()
  const rejected = user?.status === 'rejected'
  useEffect(() => {
    const timer = setInterval(refresh, 10000)
    return () => clearInterval(timer)
  }, [refresh])
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <Card className="max-w-md text-center">
        <h1 className="text-lg font-bold text-heading">{rejected ? 'Registration not approved' : 'Awaiting verification'}</h1>
        <p className="mt-2 text-sm text-body">
          {rejected ? 'The placement office did not approve this account. Please contact them.'
            : 'The placement office is reviewing your account. Recruiter features unlock as soon as it is approved.'}
        </p>
        <div className="mt-4 flex justify-center gap-2">
          {!rejected && <Button onClick={refresh}>Check again</Button>}
          <Button variant="secondary" onClick={signOut}>Sign out</Button>
        </div>
      </Card>
    </div>
  )
}

export function RecruiterDashboard() {
  const state = useLoad('/recruiter/dashboard')
  return (
    <Page title="Company">
      <Loaded {...state}>{(d) => (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard title="Job descriptions" value={d.counts.jobs} icon={<Briefcase size={20} />} />
            <StatCard title="Connection requests" value={d.counts.requests} subtitle="Waiting for your answer" icon={<UserPlus size={20} />} />
            <StatCard title="Connected candidates" value={d.counts.candidates} icon={<Users size={20} />} />
            <StatCard title="Interviews" value={d.counts.interviews} icon={<Calendar size={20} />} />
          </div>
          <Card>
            <CardTitle className="mb-3">Company profile</CardTitle>
            <CompanyForm key={d.company?.id ?? 'new'} company={d.company ?? { name: d.company_name }}
              onSave={async (v) => { await api.put('/recruiter/company', v); await state.reload() }} />
          </Card>
        </>
      )}</Loaded>
    </Page>
  )
}

export function RecruiterJobs() {
  const state = useLoad('/recruiter/jobs')
  const [editing, setEditing] = useState<any>(null)
  return (
    <Page title="Job descriptions" subtitle="The placement office reviews each one before it goes live"
      actions={<Button onClick={() => setEditing({})}>New job</Button>}>
      <Loaded {...state}>{(d) => (
        <Table head={['Title', 'Skills', 'Openings', 'Status', '']} empty="No job descriptions yet."
          rows={d.jobs.map((j: any) => [j.title, <Chips variant="plain" items={j.required_skills} />, j.openings,
            <Badge variant={j.status === 'active' ? 'success' : j.status === 'closed' ? 'default' : 'warning'}>
              {j.status === 'pending' ? 'In review' : j.status}</Badge>,
            <Button size="sm" variant="ghost" onClick={() => setEditing(j)}>Edit</Button>])} />
      )}</Loaded>
      <Modal open={!!editing} onClose={() => setEditing(null)} title={editing?.id ? 'Edit job' : 'New job'} size="xl">
        <JobForm job={editing?.id ? editing : undefined} onSave={async (v) => {
          if (editing.id) await api.put(`/recruiter/jobs/${editing.id}`, v)
          else await api.post('/recruiter/jobs', v)
          setEditing(null)
          await state.reload()
        }} />
      </Modal>
    </Page>
  )
}

function InterviewForm({ matchId, interview, onDone }: { matchId: number; interview?: any; onDone: () => void }) {
  const { values, field } = useForm({
    round: interview?.round ?? 'Technical round', date: interview?.date ?? '', time: interview?.time ?? '',
    mode: interview?.mode ?? 'Online', venue: interview?.venue ?? '', instructions: interview?.instructions ?? '',
  })
  const { busy, error, run } = useAction()
  return (
    <form className="space-y-3" onSubmit={(e) => {
      e.preventDefault()
      run(async () => {
        if (interview) await api.put(`/recruiter/interviews/${interview.id}`, values)
        else await api.post('/recruiter/interviews', { ...values, match_id: matchId })
        onDone()
      })
    }}>
      <Notice error={error} />
      <Input label="Round" required {...field('round')} />
      <div className="grid grid-cols-2 gap-3">
        <Input label="Date" type="date" required {...field('date')} />
        <Input label="Time" type="time" required {...field('time')} />
      </div>
      <Select label="Mode" {...field('mode')} options={['Online', 'Offline', 'Telephonic'].map((m) => ({ value: m, label: m }))} />
      <Input label="Location or meeting link" {...field('venue')} />
      <Textarea label="Instructions for the student (optional)" rows={3} {...field('instructions')} />
      <p className="text-xs text-muted">The student receives these details automatically by email and SMS.</p>
      <Button type="submit" loading={busy}>{interview ? 'Reschedule and notify' : 'Schedule and notify'}</Button>
    </form>
  )
}

const STATUS_LABEL: Record<string, string> = { Selected: 'Interview Selected', Rejected: 'Interview Rejected' }

/** Review a connected student's profile, schedule an interview and record the outcome. */
function CandidateProfile({ matchId, onChange }: { matchId: number; onChange: () => void }) {
  const state = useLoad(`/recruiter/candidates/${matchId}`)
  const action = useAction()
  const [scheduling, setScheduling] = useState(false)
  const [note, setNote] = useState('')
  const setStatus = (status: string) => {
    if (!window.confirm(`Record "${STATUS_LABEL[status]}" for this student? The placement office and the student are notified.`)) return
    action.run(async () => { await api.post(`/recruiter/candidates/${matchId}/status`, { status, note }); await state.reload(); onChange() }, `Recorded: ${STATUS_LABEL[status]}.`)
  }
  return (
    <Loaded {...state}>{(p) => (
      <div className="max-h-[70vh] space-y-4 overflow-y-auto pr-1 text-sm">
        <Notice error={action.error} message={action.message} />
        <div className="grid gap-2 sm:grid-cols-2">
          <p><b>{p.name}</b><br />{p.email}<br />{p.phone}</p>
          <p>{p.department}, semester {p.semester}<br />CGPA {p.cgpa} · 10th {p.tenth_pct}% · 12th {p.twelfth_pct}% · backlogs {p.backlogs}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {p.readiness && <Badge variant={readinessVariant(p.readiness.category)}>Readiness {p.readiness.score} · {p.readiness.category}</Badge>}
          <Badge variant="primary">Match {p.match_score}%</Badge>
          {p.interview_status && <Badge variant={p.interview_status === 'Selected' ? 'success' : 'danger'}>{STATUS_LABEL[p.interview_status]}</Badge>}
          {p.has_resume && <Button size="sm" variant="secondary" onClick={() => action.run(() => download(`/recruiter/candidates/${matchId}/resume`, `${p.name}-resume`))}>Download resume</Button>}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><p className="mb-1 text-xs text-muted">Matched skills</p><Chips variant="good" items={p.matched_skills} /></div>
          <div><p className="mb-1 text-xs text-muted">Missing skills</p><Chips variant="bad" items={p.missing_skills} /></div>
          <div><p className="mb-1 text-xs text-muted">All skills</p><Chips variant="plain" items={p.skills} /></div>
          <div><p className="mb-1 text-xs text-muted">Links</p>{p.github || p.linkedin ? <span>{[p.github, p.linkedin].filter(Boolean).join(' · ')}</span> : '-'}</div>
        </div>
        {(['projects', 'internships', 'certifications'] as const).map((k) => (
          <div key={k}><p className="mb-1 text-xs capitalize text-muted">{k}</p>
            {p[k].length ? <ul className="list-disc pl-5">{p[k].map((x: any, i: number) => <li key={i}>{Object.values(x).filter(Boolean).join(' · ')}</li>)}</ul> : '-'}</div>
        ))}
        <div className="rounded-btn border border-border p-3">
          <p className="mb-2 font-semibold text-heading">Interview</p>
          {p.interviews.map((i: any) => (
            <p key={i.id} className="text-xs text-body">{i.round}: {i.date} {i.time}, {i.mode} · {i.status}</p>
          ))}
          <div className="mt-2 flex flex-wrap items-end gap-2">
            <Button size="sm" variant="secondary" onClick={() => setScheduling(true)}>Schedule interview</Button>
            <div className="min-w-48 flex-1"><Input placeholder="Note with the decision (optional)" value={note} onChange={(e) => setNote(e.target.value)} /></div>
            <Button size="sm" onClick={() => setStatus('Selected')} disabled={p.interview_status === 'Selected'}>Interview Selected</Button>
            <Button size="sm" variant="danger" onClick={() => setStatus('Rejected')} disabled={p.interview_status === 'Rejected'}>Interview Rejected</Button>
          </div>
        </div>
        <div>
          <p className="mb-1 font-semibold text-heading">Status history</p>
          {p.history.length === 0 ? <p className="text-xs text-muted">No changes yet.</p> : (
            <ul className="space-y-1 text-xs text-body">
              {p.history.map((h: any, i: number) => (
                <li key={i}>{formatDateTime(h.changed_at)} · {h.kind === 'connection' ? 'Connection' : 'Interview'}: {h.old_status ? `${h.old_status} → ` : ''}<b>{h.new_status}</b> · {h.changed_by ?? 'system'}{h.note ? ` · ${h.note}` : ''}</li>
              ))}
            </ul>
          )}
        </div>
        <Modal open={scheduling} onClose={() => setScheduling(false)} title="Schedule interview" size="lg">
          <InterviewForm matchId={matchId} onDone={() => { setScheduling(false); state.reload(); onChange() }} />
        </Modal>
      </div>
    )}</Loaded>
  )
}

export function Candidates() {
  const requests = useLoad('/recruiter/requests')
  const candidates = useLoad('/recruiter/candidates')
  const interviews = useLoad('/recruiter/interviews')
  const action = useAction()
  const [open, setOpen] = useState<number | null>(null)
  const [editing, setEditing] = useState<any>(null)
  const [notes, setNotes] = useState<Record<number, string>>({})
  const refresh = async () => { await Promise.all([requests.reload(), candidates.reload(), interviews.reload()]) }
  const answer = (id: number, verb: 'accept' | 'reject') => {
    if (verb === 'reject' && !window.confirm('Reject this student connection?')) return
    action.run(async () => { await api.post(`/recruiter/requests/${id}/${verb}`, { note: notes[id] ?? '' }); await refresh() },
      verb === 'accept' ? 'Connection accepted.' : 'Connection rejected.')
  }
  return (
    <Page title="Candidates" subtitle="Students the placement office has connected to your company">
      <Notice error={action.error} message={action.message} />
      <h2 className="font-semibold text-heading">Connection requests</h2>
      <Loaded {...requests}>{(d) => d.requests.length === 0 ? <Empty>No requests are waiting.</Empty> : d.requests.map((r: any) => (
        <Card key={r.match_id}>
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <CardTitle>{r.name} for {r.title}</CardTitle>
              <p className="text-sm text-muted">{r.register_no ?? '-'} · {r.department} · CGPA {r.cgpa}</p>
            </div>
            <div className="flex items-center gap-2">
              {r.readiness && <Badge variant={readinessVariant(r.readiness)}>{r.readiness}</Badge>}
              <span className="text-xl font-bold text-primary">{r.match_score}%</span>
            </div>
          </div>
          <div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">
            <div><p className="mb-1 text-xs text-muted">Matched skills</p><Chips variant="good" items={r.matched_skills} /></div>
            <div><p className="mb-1 text-xs text-muted">Missing skills</p><Chips variant="bad" items={r.missing_skills} /></div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <div className="min-w-60 flex-1"><Input placeholder="Note (optional)" value={notes[r.match_id] ?? ''} onChange={(e) => setNotes({ ...notes, [r.match_id]: e.target.value })} /></div>
            <Button onClick={() => answer(r.match_id, 'accept')}>Accept</Button>
            <Button variant="danger" onClick={() => answer(r.match_id, 'reject')}>Reject</Button>
          </div>
        </Card>
      ))}</Loaded>
      <h2 className="font-semibold text-heading">Connected candidates</h2>
      <Loaded {...candidates}>{(d) => (
        <Table head={['Candidate', 'Role', 'Readiness', 'Match', 'Interview', 'Interview status', '']} empty="No connected candidates yet."
          rows={d.candidates.map((c: any) => [<span>{c.name}<br /><span className="text-xs text-muted">{c.department} · CGPA {c.cgpa}</span></span>, c.title,
            c.readiness ? <Badge variant={readinessVariant(c.readiness)}>{c.readiness}</Badge> : '-', `${c.match_score}%`,
            c.latest_interview ? `${c.latest_interview.round}: ${c.latest_interview.date} ${c.latest_interview.time} (${c.latest_interview.status})` : 'Not scheduled',
            c.interview_status ? <Badge variant={c.interview_status === 'Selected' ? 'success' : 'danger'}>{STATUS_LABEL[c.interview_status]}</Badge> : <span className="text-muted">Pending</span>,
            <Button size="sm" variant="secondary" onClick={() => setOpen(c.match_id)}>Review profile</Button>])} />
      )}</Loaded>
      <h2 className="font-semibold text-heading">Interviews</h2>
      <Loaded {...interviews}>{(d) => (
        <Table head={['Candidate', 'Role', 'Round', 'When', 'Mode', 'Status', '']} empty="No interviews yet."
          rows={d.interviews.map((i: any) => [i.name, i.role, i.round, formatDateTime(`${i.date}T${i.time}`), i.mode, i.status,
            i.status === 'Scheduled' ? <Button size="sm" variant="ghost" onClick={() => setEditing(i)}>Reschedule</Button> : ''])} />
      )}</Loaded>
      <Modal open={open !== null} onClose={() => setOpen(null)} title="Candidate profile" size="xl">
        {open !== null && <CandidateProfile matchId={open} onChange={refresh} />}
      </Modal>
      <Modal open={!!editing} onClose={() => setEditing(null)} title="Reschedule interview" size="lg">
        {editing && <InterviewForm matchId={editing.match_id} interview={editing} onDone={() => { setEditing(null); refresh() }} />}
      </Modal>
    </Page>
  )
}
