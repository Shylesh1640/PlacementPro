import { useEffect, useState } from 'react'
import { api, download } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { splitList } from '../../lib/utils'
import { Button, Card, CardTitle, Input, ProgressBar, Textarea } from '../../components/ui'
import { Loaded, Notice, Page, useAction, useLoad } from '../../components/common'
import { ReadinessCard } from './ReadinessCard'

type Item = Record<string, string>

/** Details a student who registered themselves must enter: [key, label, input props]. */
const SELF_FIELDS: [string, string, Record<string, any>][] = [
  ['register_no', 'Register number', {}], ['department', 'Department', {}],
  ['semester', 'Semester', { type: 'number', min: 1, max: 10 }],
  ['cgpa', 'CGPA (out of 10)', { type: 'number', min: 0, max: 10, step: '0.01' }],
  ['tenth_pct', '10th %', { type: 'number', min: 0, max: 100, step: '0.01' }],
  ['twelfth_pct', '12th / Diploma %', { type: 'number', min: 0, max: 100, step: '0.01' }],
  ['backlogs', 'Active backlogs', { type: 'number', min: 0 }],
]

const ADMIN_FIELDS: [string, string][] = [
  ['name', 'Name'], ['email', 'Email'], ['register_no', 'Register number'], ['department', 'Department'],
  ['semester', 'Semester'], ['cgpa', 'CGPA'], ['tenth_pct', '10th %'], ['twelfth_pct', '12th / Diploma %'],
  ['backlogs', 'Backlogs'],
]
const LISTS: Record<string, { title: string; fields: [string, string][] }> = {
  projects: { title: 'Projects', fields: [['title', 'Title'], ['tech', 'Technologies used'], ['description', 'What you built']] },
  internships: { title: 'Internships', fields: [['company', 'Company'], ['role', 'Role'], ['duration', 'Duration'], ['description', 'What you did']] },
  certifications: { title: 'Certifications', fields: [['name', 'Name'], ['issuer', 'Issued by'], ['year', 'Year']] },
}
const STEPS = ['Your details', 'Resume', 'Skills', 'Projects', 'Internships', 'Certifications', 'Links and preferences']

function ItemList({ kind, items, onChange }: { kind: string; items: Item[]; onChange: (items: Item[]) => void }) {
  const { title, fields } = LISTS[kind]
  return (
    <div className="space-y-4">
      {items.length === 0 && <p className="text-sm text-muted">Nothing added yet. Leave this empty if you have none.</p>}
      {items.map((item, i) => (
        <div key={i} className="grid gap-3 rounded-btn border border-border p-3 sm:grid-cols-2">
          {fields.map(([key, text]) => {
            const props = {
              label: text, value: item[key] ?? '',
              onChange: (e: { target: { value: string } }) =>
                onChange(items.map((x, j) => (j === i ? { ...x, [key]: e.target.value } : x))),
            }
            return key === 'description'
              ? <div key={key} className="sm:col-span-2"><Textarea {...props} rows={2} /></div>
              : <Input key={key} {...props} />
          })}
          <div><Button variant="ghost" size="sm" onClick={() => onChange(items.filter((_, j) => j !== i))}>Remove</Button></div>
        </div>
      ))}
      <Button variant="secondary" size="sm" onClick={() => onChange([...items, {}])}>Add to {title.toLowerCase()}</Button>
    </div>
  )
}

function Editor({ initial, wizard }: { initial: any; wizard: boolean }) {
  const { refresh, signOut } = useAuth()
  const o = initial.onboarding
  const [step, setStep] = useState<number>(wizard ? Math.min(o.step, STEPS.length - 1) : 1)
  const [resume, setResume] = useState<string>(o.resume_name ?? '')
  const [skills, setSkills] = useState<string>(o.skills.join(', '))
  const [roles, setRoles] = useState<string>(o.preferred_roles.join(', '))
  const [lists, setLists] = useState<Record<string, Item[]>>({
    projects: o.projects, internships: o.internships, certifications: o.certifications,
  })
  const [github, setGithub] = useState<string>(o.github ?? '')
  const [linkedin, setLinkedin] = useState<string>(o.linkedin ?? '')
  const [rating, setRating] = useState<number>(o.communication_rating ?? 0)
  const { busy, error, message, run } = useAction()
  const mine = initial.admin_fields
  // A student who registered themselves enters their academic details; others are filled in by the placement office.
  const selfEntry = !!mine.self_registered && !o.completed
  const [details, setDetails] = useState<Record<string, any>>({
    ...Object.fromEntries(SELF_FIELDS.map(([k]) => [k, mine[k] ?? ''])), backlogs: mine.backlogs ?? 0, phone: mine.phone ?? '',
  })
  const saveDetails = () => api.put('/student/details', selfEntry ? details : { phone: details.phone })

  const save = (next: number) => api.put('/student/onboarding', {
    skills: splitList(skills), preferred_roles: splitList(roles), ...lists, github, linkedin,
    communication_rating: rating || null, step: next,
  })

  const move = (next: number) => run(async () => {
    if (step === 0 && next > 0) await saveDetails()
    await save(next)
    setStep(next)
  })
  const finish = () => run(async () => {
    await save(step)
    await api.post('/student/onboarding/complete')
    await refresh()
  })

  const body = [
    <div key="details" className="space-y-4">
      <p className="text-sm text-body">
        {selfEntry ? 'Enter your academic details exactly as on your marksheets. The placement office can correct them later.'
          : 'The placement office entered these. Contact them if anything is wrong.'}
      </p>
      <dl className="grid gap-3 sm:grid-cols-3">
        {ADMIN_FIELDS.filter(([key]) => !(selfEntry && key !== 'name' && key !== 'email')).map(([key, text]) => (
          <div key={key} className="rounded-btn bg-gray-50 px-3 py-2">
            <dt className="text-xs text-muted">{text}</dt>
            <dd className="break-words text-sm font-medium text-heading">{mine[key]}</dd>
          </div>
        ))}
      </dl>
      {selfEntry && (
        <div className="grid gap-3 sm:grid-cols-2">
          {SELF_FIELDS.map(([key, text, props]) => (
            <Input key={key} label={text} required={key !== 'backlogs'} {...props} value={details[key]}
              onChange={(e) => setDetails({ ...details, [key]: e.target.value })} />
          ))}
        </div>
      )}
      <Input label="Mobile number (interview alerts are sent here by SMS)" required inputMode="tel" placeholder="9876543210"
        value={details.phone} onChange={(e) => setDetails({ ...details, phone: e.target.value })} />
    </div>,
    <div key="resume" className="space-y-2">
      <label className="block text-sm font-medium text-heading" htmlFor="resume">Resume (PDF or DOCX, up to 5 MB) *</label>
      <input id="resume" type="file" accept=".pdf,.docx" disabled={busy} className="text-sm"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) run(async () => setResume((await api.upload('/student/onboarding/resume', file)).resume_name), 'Resume uploaded.')
        }} />
      {resume && <p className="text-sm text-success">Current file: {resume}</p>}
    </div>,
    <Input key="skills" label="Skills, separated by commas *" placeholder="Python, SQL, HTML" value={skills}
      onChange={(e) => setSkills(e.target.value)} />,
    <ItemList key="projects" kind="projects" items={lists.projects} onChange={(v) => setLists({ ...lists, projects: v })} />,
    <ItemList key="internships" kind="internships" items={lists.internships} onChange={(v) => setLists({ ...lists, internships: v })} />,
    <ItemList key="certifications" kind="certifications" items={lists.certifications} onChange={(v) => setLists({ ...lists, certifications: v })} />,
    <div key="links" className="space-y-3">
      <Input label="GitHub profile link" placeholder="github.com/yourname" value={github} onChange={(e) => setGithub(e.target.value)} />
      <Input label="LinkedIn profile link" placeholder="linkedin.com/in/yourname" value={linkedin} onChange={(e) => setLinkedin(e.target.value)} />
      <Input label="Preferred job roles, separated by commas *" placeholder="Software Developer, QA Engineer" value={roles} onChange={(e) => setRoles(e.target.value)} />
      <fieldset>
        <legend className="mb-1 text-xs font-medium text-body">How would you rate your communication skills? *</legend>
        <div className="flex gap-2">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} type="button" aria-pressed={rating === n} onClick={() => setRating(n)}
              className={`h-9 w-9 rounded-btn border text-sm ${rating === n ? 'border-primary bg-primary text-white' : 'border-border text-body'}`}>{n}</button>
          ))}
        </div>
      </fieldset>
    </div>,
  ]

  const first = wizard ? 0 : 1
  return (
    <Card>
      <ProgressBar value={step - first + 1} max={STEPS.length - first} label={`${STEPS[step]} (step ${step - first + 1} of ${STEPS.length - first})`} />
      <div className="my-5">{body[step]}</div>
      <Notice error={error} message={message} />
      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="secondary" disabled={step === first || busy} onClick={() => move(step - 1)}>Back</Button>
        <div className="flex gap-2">
          <Button variant="ghost" disabled={busy} onClick={() => run(() => save(step), 'Saved.')}>Save</Button>
          {wizard && <Button variant="ghost" onClick={() => run(async () => { await save(step); signOut() })}>Save and sign out</Button>}
          {step < STEPS.length - 1
            ? <Button loading={busy} onClick={() => move(step + 1)}>Next</Button>
            : wizard && <Button loading={busy} onClick={finish}>Finish</Button>}
        </div>
      </div>
    </Card>
  )
}

/** Mandatory first-login wizard: there is no way to reach another page until it is finished. */
export function OnboardingWizard() {
  const state = useLoad('/student/onboarding')
  return (
    <div className="mx-auto max-w-3xl p-4 md:py-10">
      <h1 className="text-xl font-bold text-heading">Complete your placement profile</h1>
      <p className="mb-4 text-sm text-body">Required before you can use the portal. You can save and continue later.</p>
      <Loaded {...state}>{(data) => <Editor initial={data} wizard />}</Loaded>
    </div>
  )
}

export function ScoreCard({ score }: { score: { score: number; breakdown: any[] } }) {
  const { busy, error, run } = useAction()
  return (
    <Card>
      <div className="mb-3 flex items-center justify-between">
        <CardTitle>Profile Score: {score.score} / 100</CardTitle>
        <Button size="sm" variant="secondary" loading={busy}
          onClick={() => run(() => download('/student/profile-score/report.pdf', 'profile-score-report.pdf'))}>
          Download PDF
        </Button>
      </div>
      <Notice error={error} />
      <div className="space-y-2">
        {score.breakdown.map((b) => (
          <ProgressBar key={b.key} value={b.ratio * 100} label={`${b.label}: ${b.points} / ${b.max_points}`} />
        ))}
      </div>
    </Card>
  )
}

function ContactCard() {
  const state = useLoad('/student/onboarding')
  const [phone, setPhone] = useState<string | null>(null)
  const { busy, error, message, run } = useAction()
  return (
    <Loaded {...state}>{(data) => (
      <Card>
        <CardTitle className="mb-2">Mobile number</CardTitle>
        <p className="mb-3 text-sm text-body">Interview details are sent to this number by SMS, and to your email.</p>
        <Notice error={error} message={message} />
        <div className="flex flex-wrap items-end gap-3">
          <div className="w-64"><Input label="Mobile number" inputMode="tel" value={phone ?? data.admin_fields.phone ?? ''}
            onChange={(e) => setPhone(e.target.value)} /></div>
          <Button variant="secondary" loading={busy} disabled={phone === null}
            onClick={() => run(async () => { await api.put('/student/details', { phone }); await state.reload(); setPhone(null) }, 'Saved.')}>
            Save number
          </Button>
        </div>
      </Card>
    )}</Loaded>
  )
}

export function Profile() {
  const state = useLoad('/student/onboarding')
  const score = useLoad('/student/profile-score')
  const summary = useLoad('/student/dashboard')
  useEffect(() => {
    const timer = setInterval(score.reload, 8000) // reflect saves made in the editor
    return () => clearInterval(timer)
  }, [score.reload])
  return (
    <Page title="My profile">
      <Loaded {...summary}>{(data) => <ReadinessCard data={data} />}</Loaded>
      <ContactCard />
      <Loaded {...score}>{(data) => <ScoreCard score={data} />}</Loaded>
      <Loaded {...state}>{(data) => <Editor initial={data} wizard={false} />}</Loaded>
    </Page>
  )
}
