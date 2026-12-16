import { useState } from 'react'
import { api } from '../../lib/api'
import { label, splitList } from '../../lib/utils'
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

export function Settings() {
  const state = useLoad('/admin/settings')
  return (
    <Page title="Settings" subtitle="Criteria, weightings and thresholds">
      <Loaded {...state}>{(d) => Object.keys(TITLES).map((name) => <Section key={name} name={name} initial={d[name]} />)}</Loaded>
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
