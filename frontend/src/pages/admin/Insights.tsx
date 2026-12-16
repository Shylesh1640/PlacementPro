import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Briefcase, ShieldAlert, UserCheck, Users } from 'lucide-react'
import { api, download } from '../../lib/api'
import { label } from '../../lib/utils'
import { Button, Card, CardTitle, Input, Select, StatCard } from '../../components/ui'
import { Empty, Loaded, Notice, Page, Table, useAction, useLoad } from '../../components/common'

const READINESS = [['Ready', '#16A34A'], ['Needs Improvement', '#F59E0B'], ['At Risk', '#EF4444'], ['Not assessed', '#9CA3AF']]

function ReadinessChart({ departments }: { departments: any[] }) {
  return (
    <ResponsiveContainer width="100%" height={280}>
      <BarChart data={departments.map((d) => ({ department: d.department, ...d.categories }))}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="department" fontSize={12} />
        <YAxis allowDecimals={false} fontSize={12} />
        <Tooltip />
        <Legend />
        {READINESS.map(([key, colour]) => <Bar key={key} dataKey={key} stackId="a" fill={colour} />)}
      </BarChart>
    </ResponsiveContainer>
  )
}

export function AdminDashboard() {
  const state = useLoad('/admin/dashboard')
  return (
    <Page title="Placement office dashboard">
      <Loaded {...state}>{(d) => (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard title="Students" value={d.counts.students} icon={<Users size={20} />} />
            <StatCard title="Active jobs" value={d.counts.active_jobs} subtitle={`${d.counts.pending_jobs} awaiting review`} icon={<Briefcase size={20} />} />
            <StatCard title="Unreviewed alerts" value={d.counts.unreviewed_alerts} icon={<ShieldAlert size={20} />} />
            <StatCard title="Placed" value={d.counts.placed} subtitle={`${d.counts.scheduled_interviews} interview(s) scheduled`} icon={<UserCheck size={20} />} />
          </div>
          <div className="flex flex-wrap gap-4 text-sm">
            <Link className="text-primary" to="/admin/recruiters">{d.counts.pending_recruiters} recruiter(s) to verify</Link>
            <Link className="text-primary" to="/admin/approvals">{d.counts.pending_approvals} match(es) to review</Link>
          </div>
          <Card>
            <CardTitle className="mb-3">Readiness by department</CardTitle>
            {d.departments.length ? <ReadinessChart departments={d.departments} /> : <Empty>Add students to see the distribution.</Empty>}
          </Card>
        </>
      )}</Loaded>
    </Page>
  )
}

export function Reports() {
  const [department, setDepartment] = useState('')
  const suffix = department ? `?department=${encodeURIComponent(department)}` : ''
  const state = useLoad(`/admin/reports/departments${suffix}`)
  const action = useAction()
  return (
    <Page title="Reports and analytics" subtitle="Individual reports are on each student's page" actions={<>
      <Button variant="secondary" onClick={() => action.run(() => download(`/admin/reports/departments.csv${suffix}`, 'department-report.csv'))}>Export CSV</Button>
      <Button onClick={() => action.run(() => download(`/admin/reports/departments.pdf${suffix}`, 'department-report.pdf'))}>Export PDF</Button>
    </>}>
      <Notice error={action.error} />
      <Loaded {...state}>{(d) => (
        <>
          <div className="w-64"><Select value={department} onChange={(e) => setDepartment(e.target.value)}
            options={[{ value: '', label: 'All departments' }, ...d.all_departments.map((x: string) => ({ value: x, label: x }))]} /></div>
          {d.departments.length === 0 ? <Empty>No students yet.</Empty> : (
            <>
              <Card><CardTitle className="mb-3">Readiness categories</CardTitle><ReadinessChart departments={d.departments} /></Card>
              <Card>
                <CardTitle className="mb-3">Average assessment score</CardTitle>
                <ResponsiveContainer width="100%" height={260}>
                  <BarChart data={d.departments.map((x: any) => ({ department: x.department, ...x.assessment }))}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="department" fontSize={12} /><YAxis domain={[0, 100]} fontSize={12} /><Tooltip /><Legend />
                    <Bar dataKey="aptitude" name="Aptitude" fill="#4F46E5" />
                    <Bar dataKey="programming" name="Programming" fill="#0EA5E9" />
                    <Bar dataKey="communication" name="Communication" fill="#A855F7" />
                  </BarChart>
                </ResponsiveContainer>
              </Card>
              <Table head={['Department', 'Students', 'Ready', 'Needs Imp.', 'At Risk', 'Approved', 'Scheduled', 'Completed', 'Selected', 'Rejected', 'Withdrawn', 'Placed']}
                empty="" rows={d.departments.map((x: any) => [x.department, x.students, x.categories.Ready, x.categories['Needs Improvement'],
                  x.categories['At Risk'], x.approved, x.interviews.Scheduled, x.interviews.Completed, x.interviews.Selected,
                  x.interviews.Rejected, x.interviews.Withdrawn, x.placed])} />
              <Table head={['Department', 'Common skill gaps (students)', 'Training needs (students)']} empty=""
                rows={d.departments.map((x: any) => [x.department,
                  x.gaps.map((g: any) => `${g.name}: ${g.students}`).join(' · ') || '-',
                  x.training.map((g: any) => `${g.name}: ${g.students}`).join(' · ') || '-'])} />
            </>
          )}
        </>
      )}</Loaded>
    </Page>
  )
}

function ModelChart({ name }: { name: string }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    let made = ''
    api.blob(`/admin/model/charts/${name}`).then((b) => { made = URL.createObjectURL(b); setUrl(made) }).catch(() => {})
    return () => { if (made) URL.revokeObjectURL(made) }
  }, [name])
  return url ? <img src={url} alt={label(name.replace('.png', ''))} className="w-full rounded-btn border border-border" /> : null
}

export function Model() {
  const state = useLoad('/admin/model')
  const [file, setFile] = useState<File | null>(null)
  const action = useAction()
  return (
    <Page title="Readiness model" subtitle="Trained locally with scikit-learn on a public dataset. It is not a pretrained model.">
      <Notice error={action.error} message={action.message} />
      <Loaded {...state}>{(d) => (
        <>
          {!d.matching_model && <Notice error="The job-matching model is not installed. Run npm run setup." />}
          {!d.metrics ? <Empty>No model has been trained. Run npm run setup.</Empty> : (
            <Card>
              <CardTitle>{label(d.metrics.model)} · {d.metrics.version}</CardTitle>
              <p className="mb-3 text-sm text-body">{d.metrics.public_rows} public rows + {d.metrics.validated_local_rows} validated local rows.</p>
              <Table head={['Held-out metric', 'Value']} empty=""
                rows={['accuracy', 'majority_class_baseline_accuracy', 'precision', 'recall', 'f1', 'roc_auc', 'test_rows']
                  .map((k) => [label(k), d.metrics.holdout[k]])} />
              <p className="mt-3 text-xs text-muted">The public data is from an MBA campus, not this college. Treat the probability as one indicator, and retrain once local outcomes exist.</p>
            </Card>
          )}
          <div className="grid gap-4 md:grid-cols-2">{d.charts.map((c: string) => <ModelChart key={c + d.metrics?.version} name={c} />)}</div>
          <Card>
            <CardTitle className="mb-2">Retrain with validated data</CardTitle>
            <p className="mb-3 text-sm text-body">
              Uses the public data plus {d.validated_outcomes} recorded placement outcome(s). Optionally add a CSV with columns
              ssc_p, hsc_p, degree_p, etest_p, workex, status.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <Input type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <Button loading={action.busy} onClick={() => action.run(async () => { await api.upload('/admin/model/retrain', file); await state.reload() }, 'Model retrained and scores updated.')}>
                Retrain with validated data
              </Button>
            </div>
          </Card>
        </>
      )}</Loaded>
    </Page>
  )
}
