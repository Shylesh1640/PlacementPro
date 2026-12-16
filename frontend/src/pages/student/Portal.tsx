import { Link, useNavigate } from 'react-router-dom'
import { api, download } from '../../lib/api'
import { formatDateTime, label, readinessVariant } from '../../lib/utils'
import { Badge, Button, Card, CardTitle, ProgressBar } from '../../components/ui'
import { Chips, Empty, Loaded, Notice, Page, Table, useAction, useLoad } from '../../components/common'

export function StudentDashboard() {
  const state = useLoad('/student/dashboard')
  const report = useAction()
  return (
    <Page title="Dashboard" actions={
      <Button variant="secondary" loading={report.busy}
        onClick={() => report.run(() => download('/student/report.pdf', 'placement-report.pdf'))}>
        Download my report
      </Button>}>
      <Notice error={report.error} />
      <Loaded {...state}>{(d) => (
        <>
          {d.rejected.map((r: any, i: number) => (
            <div key={i} className="rounded-card border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              <b>{r.title} at {r.company_name} was not approved yet.</b> {r.review_note}{' '}
              <Link to="/student/training" className="font-medium underline">Retrain and re-assess</Link>
            </div>
          ))}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardTitle>Placement readiness</CardTitle>
              {d.readiness ? (
                <div className="mt-2">
                  <p className="text-4xl font-bold text-heading">{d.readiness.final_score}</p>
                  <Badge variant={readinessVariant(d.readiness.category)}>{d.readiness.category}</Badge>
                  <p className="mt-2 text-xs text-muted">
                    Rule score {d.readiness.rule_score}
                    {d.readiness.ml_probability !== null && ` · model estimate ${Math.round(d.readiness.ml_probability * 100)}%`}
                  </p>
                </div>
              ) : <p className="mt-2 text-sm text-muted">Appears after you take all three assessments.</p>}
            </Card>
            <Card>
              <CardTitle>Scores</CardTitle>
              <div className="mt-2 space-y-2">
                <ProgressBar value={d.profile_score.score} label="Profile" />
                {['aptitude', 'programming', 'communication'].map((c) => d.category_scores[c] !== undefined
                  ? <ProgressBar key={c} value={d.category_scores[c]} label={label(c)} />
                  : <p key={c} className="text-sm text-muted">{label(c)}: not taken</p>)}
              </div>
              <Link to="/student/profile" className="mt-2 inline-block text-xs text-primary">Profile score breakdown</Link>
            </Card>
            <Card>
              <CardTitle>Next steps</CardTitle>
              <ul className="mt-2 space-y-2 text-sm">
                {d.next_steps.length === 0 && <li className="text-muted">You are up to date.</li>}
                {d.next_steps.map((s: any) => <li key={s.text}><Link className="text-primary" to={s.link}>{s.text} →</Link></li>)}
              </ul>
            </Card>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <Card>
              <CardTitle>Strengths</CardTitle>
              <div className="mt-2"><Chips variant="good" items={d.strengths.map((s: any) => `${s.topic} ${s.score}%`)} /></div>
            </Card>
            <Card>
              <CardTitle>Weak topics</CardTitle>
              <div className="mt-2"><Chips variant="bad" items={d.weaknesses.map((s: any) => `${s.topic} ${s.score}%`)} /></div>
            </Card>
          </div>
          {d.readiness && (
            <Card>
              <CardTitle>Top contributing factors</CardTitle>
              <div className="mt-2 grid gap-4 md:grid-cols-2">
                <Table head={['Score component', 'Value', 'Points vs Ready line']} empty=""
                  rows={d.readiness.factors.components.slice(0, 4).map((f: any) => [f.name, f.value,
                    <span className={f.impact >= 0 ? 'text-success' : 'text-danger'}>{f.impact > 0 ? '+' : ''}{f.impact}</span>])} />
                <Table head={['Model input', 'Value', 'Effect on estimate']} empty="No model available."
                  rows={d.readiness.factors.model.slice(0, 4).map((f: any) => [f.name, f.value,
                    <span className={f.impact >= 0 ? 'text-success' : 'text-danger'}>{f.impact > 0 ? '+' : ''}{f.impact} pts</span>])} />
              </div>
            </Card>
          )}
        </>
      )}</Loaded>
    </Page>
  )
}

export function Training() {
  const gaps = useLoad('/student/skill-gaps')
  const recs = useLoad('/student/recommendations')
  const navigate = useNavigate()
  const { error, run } = useAction()
  return (
    <Page title="Skill gaps and training" subtitle="Watch a video, mark it watched, then re-assess">
      <Notice error={error} />
      <Loaded {...recs}>{(data) => data.recommendations.length === 0
        ? <Empty>No training recommended right now. Recommendations appear when a score or topic falls below the threshold.</Empty>
        : (
          <div className="grid gap-4 lg:grid-cols-2">
            {data.recommendations.map((r: any) => (
              <Card key={r.id}>
                <p className="text-xs text-muted">{label(r.category)} · {r.topic}{r.topic_score !== null && ` · your score ${r.topic_score}%`}</p>
                <p className="mb-2 text-sm font-semibold text-heading">{r.title}</p>
                <iframe className="aspect-video w-full rounded-btn" title={r.title} loading="lazy"
                  src={`https://www.youtube-nocookie.com/embed/${r.youtube_id}?rel=0`}
                  referrerPolicy="strict-origin-when-cross-origin"
                  sandbox="allow-scripts allow-same-origin allow-presentation"
                  allow="encrypted-media; picture-in-picture; fullscreen" allowFullScreen />
                <p className="mt-1 text-xs text-muted">{r.channel}</p>
                <div className="mt-3 flex gap-2">
                  {r.status === 'watched' ? (
                    <>
                      <Badge variant="success">Watched</Badge>
                      <Button size="sm" onClick={() => navigate('/student/assessments')}>Reattempt Test</Button>
                    </>
                  ) : (
                    <Button size="sm" variant="secondary"
                      onClick={() => run(async () => { await api.post(`/student/recommendations/${r.id}/watched`); await recs.reload() })}>
                      Mark as watched
                    </Button>
                  )}
                </div>
              </Card>
            ))}
          </div>
        )}</Loaded>
      <Loaded {...gaps}>{(data) => (
        <Table head={['Category', 'Topic', 'Score', 'Status']} empty="Take an assessment to see your skill gaps."
          rows={data.gaps.map((g: any) => [label(g.category), g.topic || <b>Overall</b>, `${g.score}% (${g.correct}/${g.total})`,
            <Badge variant={g.is_weak ? 'danger' : 'success'}>{g.is_weak ? `Below ${data.threshold}%` : 'Strength'}</Badge>])} />
      )}</Loaded>
    </Page>
  )
}

export function Jobs() {
  const state = useLoad('/student/jobs')
  return (
    <Page title="Job matches" subtitle="Eligibility, match score and the skills behind it">
      <Loaded {...state}>{(data) => data.matches.length === 0
        ? <Empty>No jobs have been evaluated for you yet.</Empty>
        : data.matches.map((m: any) => (
          <Card key={m.id}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <CardTitle>{m.title}</CardTitle>
                <p className="text-sm text-muted">{m.company_name}{m.location && ` · ${m.location}`}</p>
              </div>
              <div className="flex items-center gap-2">
                {m.match_score !== null && <span className="text-2xl font-bold text-primary">{m.match_score}%</span>}
                <Badge variant={m.eligible ? 'success' : 'danger'}>{m.eligible ? 'Eligible' : 'Not eligible'}</Badge>
                {m.eligible ? <Badge variant={m.approval_status === 'approved' ? 'success' : m.approval_status === 'rejected' ? 'danger' : 'warning'}>
                  {m.approval_status === 'pending' ? 'Awaiting review' : m.approval_status === 'approved' ? 'Connected' : 'Not approved'}
                </Badge> : null}
              </div>
            </div>
            <p className="my-2 whitespace-pre-wrap text-sm text-body">{m.description}</p>
            {m.eligible ? (
              <div className="grid gap-2 text-sm sm:grid-cols-2">
                <div><p className="mb-1 text-xs text-muted">Matched skills</p><Chips variant="good" items={m.matched_skills} /></div>
                <div><p className="mb-1 text-xs text-muted">Missing skills</p><Chips variant="bad" items={m.missing_skills} /></div>
              </div>
            ) : null}
            <ul className="mt-3 text-xs">
              {m.eligibility_reasons.map((c: any) => (
                <li key={c.name} className={c.passed ? 'text-muted' : 'text-danger'}>{c.passed ? '✓' : '✗'} {c.name}: {c.detail}</li>
              ))}
            </ul>
          </Card>
        ))}</Loaded>
    </Page>
  )
}

export function Interviews() {
  const state = useLoad('/student/interviews')
  return (
    <Page title="Interviews">
      <Loaded {...state}>{(data) => (
        <Table head={['Company', 'Role', 'Round', 'Date and time', 'Mode', 'Venue / link', 'Status', 'Outcome note']}
          empty="No interviews scheduled yet."
          rows={data.interviews.map((i: any) => [i.company_name, i.role, i.round, formatDateTime(`${i.date}T${i.time}`), i.mode,
            i.venue || '-', <Badge variant="primary">{i.status}</Badge>, i.outcome || '-'])} />
      )}</Loaded>
    </Page>
  )
}
