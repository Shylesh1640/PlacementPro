import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { formatDateTime } from '../lib/utils'
import { Badge, Button, Card, CardTitle, Modal, StatCard } from '../components/ui'
import { Chips, Loaded, Page, Table, useLoad } from '../components/common'
import { CompanyForm, JobForm } from '../components/forms'
import { Briefcase, Calendar, Users } from 'lucide-react'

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
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard title="Job descriptions" value={d.counts.jobs} icon={<Briefcase size={20} />} />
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

export function Candidates() {
  const candidates = useLoad('/recruiter/candidates')
  const interviews = useLoad('/recruiter/interviews')
  return (
    <Page title="Candidates" subtitle="Students the placement office has approved for your jobs">
      <Loaded {...candidates}>{(d) => (
        <Table head={['Candidate', 'Email', 'Department', 'CGPA', 'Role', 'Match', 'Matched skills']} empty="No candidates connected yet."
          rows={d.candidates.map((c: any) => [c.name, c.email, c.department, c.cgpa, c.title, `${c.match_score}%`,
            <Chips variant="good" items={c.matched_skills} />])} />
      )}</Loaded>
      <h2 className="font-semibold text-heading">Interviews</h2>
      <Loaded {...interviews}>{(d) => (
        <Table head={['Candidate', 'Role', 'Round', 'When', 'Mode', 'Status']} empty="No interviews yet."
          rows={d.interviews.map((i: any) => [i.name, i.role, i.round, formatDateTime(`${i.date}T${i.time}`), i.mode, i.status])} />
      )}</Loaded>
    </Page>
  )
}
