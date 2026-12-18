import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../lib/api'
import { formatDateTime, label } from '../../lib/utils'
import { Badge, Button, Card, CardTitle, Input, Modal, Select, Textarea } from '../../components/ui'
import { Loaded, Notice, Page, Table, useAction, useLoad } from '../../components/common'
import { useForm } from '../auth'

const CATEGORIES = ['aptitude', 'programming', 'communication']
const options = (values: string[], all?: string) => [
  ...(all ? [{ value: '', label: all }] : []), ...values.map((v) => ({ value: v, label: label(v) })),
]

function QuestionForm({ question, onDone }: { question?: any; onDone: () => void }) {
  const { values, field } = useForm(question ?? {
    category: 'aptitude', difficulty: 'easy', topic: '', question: '', option_a: '', option_b: '', option_c: '', option_d: '', answer: 'A',
  })
  const { busy, error, run } = useAction()
  return (
    <form className="max-h-[70vh] space-y-3 overflow-y-auto pr-1" onSubmit={(e) => {
      e.preventDefault()
      run(async () => {
        if (question) await api.put(`/admin/questions/${question.id}`, values)
        else await api.post('/admin/questions', values)
        onDone()
      })
    }}>
      <Notice error={error} />
      <div className="grid grid-cols-3 gap-3">
        <Select label="Category" {...field('category')} options={options(CATEGORIES)} />
        <Select label="Difficulty" {...field('difficulty')} options={options(['easy', 'medium', 'hard'])} />
        <Input label="Topic" required {...field('topic')} />
      </div>
      <Textarea label="Question" required rows={3} {...field('question')} />
      {['a', 'b', 'c', 'd'].map((k) => <Input key={k} label={`Option ${k.toUpperCase()}`} required {...field(`option_${k}`)} />)}
      <Select label="Correct option" {...field('answer')} options={['A', 'B', 'C', 'D'].map((v) => ({ value: v, label: v }))} />
      <Button type="submit" loading={busy}>Save question</Button>
    </form>
  )
}

function Criteria() {
  const state = useLoad('/admin/assessments')
  const action = useAction()
  const [edits, setEdits] = useState<Record<number, any>>({})
  return (
    <Card>
      <CardTitle className="mb-3">Assessment criteria</CardTitle>
      <Notice error={action.error} message={action.message} />
      <Loaded {...state}>{(d) => (
        <div className="space-y-3">
          {d.assessments.map((a: any) => {
            const v = { ...a, ...edits[a.id] }
            const set = (patch: any) => setEdits({ ...edits, [a.id]: { ...edits[a.id], ...patch } })
            return (
              <div key={a.id} className="grid items-end gap-2 md:grid-cols-[2fr_1fr_1fr_auto_auto]">
                <Input label={`${label(a.category)} title (${a.bank_size} questions in bank)`} value={v.title} onChange={(e) => set({ title: e.target.value })} />
                <Input label="Questions per test" type="number" min={1} max={100} value={v.num_questions} onChange={(e) => set({ num_questions: e.target.value })} />
                <Input label="Minutes" type="number" min={1} max={240} value={v.duration_min} onChange={(e) => set({ duration_min: e.target.value })} />
                <label className="flex items-center gap-2 pb-2 text-sm"><input type="checkbox" checked={!!v.active} onChange={(e) => set({ active: e.target.checked })} /> Active</label>
                <Button variant="secondary" onClick={() => action.run(async () => { await api.put(`/admin/assessments/${a.id}`, v); await state.reload() }, 'Saved.')}>Save</Button>
              </div>
            )
          })}
        </div>
      )}</Loaded>
    </Card>
  )
}

export function Questions() {
  const [filter, setFilter] = useState({ category: '', difficulty: '', source: '', q: '' })
  const [page, setPage] = useState(1)
  const query = new URLSearchParams({ ...filter, page: String(page) }).toString()
  const state = useLoad(`/admin/questions?${query}`)
  const [form, setForm] = useState<any>(null)
  const action = useAction()
  const change = (patch: Partial<typeof filter>) => { setFilter({ ...filter, ...patch }); setPage(1) }
  const act = (fn: () => Promise<unknown>) => action.run(async () => { await fn(); await state.reload() })
  return (
    <Page title="Question bank and assessment criteria" actions={<Button onClick={() => setForm({})}>Add question</Button>}>
      <Criteria />
      <div className="grid gap-2 md:grid-cols-4">
        <Select value={filter.category} onChange={(e) => change({ category: e.target.value })} options={options(CATEGORIES, 'All categories')} />
        <Select value={filter.difficulty} onChange={(e) => change({ difficulty: e.target.value })} options={options(['easy', 'medium', 'hard'], 'All difficulties')} />
        <Select value={filter.source} onChange={(e) => change({ source: e.target.value })} options={options(['original', 'added'], 'All sources')} />
        <Input placeholder="Search question text" value={filter.q} onChange={(e) => change({ q: e.target.value })} />
      </div>
      <Notice error={action.error} />
      <Loaded {...state}>{(d) => (
        <>
          <Table head={['Question', 'Category', 'Topic', 'Level', 'Answer', 'Source', 'Actions']} empty="No questions match."
            rows={d.questions.map((q: any) => [<span className={q.active ? '' : 'text-muted line-through'}>{q.question}</span>,
              label(q.category), q.topic, q.difficulty, q[`option_${q.answer.toLowerCase()}`],
              <Badge variant={q.source === 'original' ? 'primary' : 'default'}>{q.source}</Badge>,
              <span className="flex gap-1">
                <Button size="sm" variant="secondary" onClick={() => act(() => api.post(`/admin/questions/${q.id}/active`, { active: !q.active }))}>{q.active ? 'Deactivate' : 'Activate'}</Button>
                {q.source === 'added' && <>
                  <Button size="sm" variant="ghost" onClick={() => setForm(q)}>Edit</Button>
                  <Button size="sm" variant="ghost" onClick={() => window.confirm('Delete this question?') && act(() => api.del(`/admin/questions/${q.id}`))}>Delete</Button>
                </>}
              </span>])} />
          <div className="flex items-center justify-between text-sm text-muted">
            <span>{d.total} questions</span>
            <span className="flex items-center gap-2">
              <Button size="sm" variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
              Page {page} of {Math.max(1, Math.ceil(d.total / 25))}
              <Button size="sm" variant="secondary" disabled={page * 25 >= d.total} onClick={() => setPage(page + 1)}>Next</Button>
            </span>
          </div>
        </>
      )}</Loaded>
      <Modal open={!!form} onClose={() => setForm(null)} title="Question" size="xl">
        <QuestionForm question={form?.id ? form : undefined} onDone={() => { setForm(null); state.reload() }} />
      </Modal>
    </Page>
  )
}

const SECTIONS = [
  { key: 'not_reviewed', title: 'Not Reviewed Alerts', empty: 'No alerts are waiting for review.' },
  { key: 'reviewed', title: 'Reviewed Alerts', empty: 'No alerts have been reviewed yet.' },
]

export function Proctoring() {
  const [params, setParams] = useSearchParams()
  const section = ['reviewed', 'not_reviewed', 'deleted'].includes(params.get('section') ?? '') ? params.get('section')! : 'not_reviewed'
  const [filter, setFilter] = useState({ type: '', severity: '' })
  const state = useLoad(`/admin/proctoring/events?${new URLSearchParams({ ...filter, section })}`)
  const attempt = params.get('attempt')
  const [notes, setNotes] = useState<Record<number, string>>({})
  const action = useAction()
  const types = ['tab_switch', 'fullscreen_exit', 'copy_paste', 'no_face', 'multiple_faces', 'camera_denied']
  const go = (next: string) => setParams((p) => { const q = new URLSearchParams(p); q.set('section', next); q.delete('attempt'); return q })
  const act = (id: number, verb: string, body: object = {}) =>
    action.run(async () => { await api.post(`/admin/proctoring/events/${id}/${verb}`, body); await state.reload() })
  const counts = state.data?.counts ?? { reviewed: 0, not_reviewed: 0, deleted: 0 }
  const current = SECTIONS.find((x) => x.key === section)

  return (
    <Page title="Proctoring alerts review" subtitle="Alerts are indicators for review, not proof of malpractice.">
      <div role="tablist" className="flex flex-wrap gap-2">
        {SECTIONS.map((x) => (
          <button key={x.key} role="tab" aria-selected={section === x.key} onClick={() => go(x.key)}
            className={`rounded-btn border px-4 py-2 text-sm font-medium ${section === x.key ? 'border-primary bg-primary-tint text-primary' : 'border-border bg-white text-body'}`}>
            {x.title} <span className="ml-1 rounded-full bg-white px-2 text-xs">{counts[x.key as keyof typeof counts]}</span>
          </button>
        ))}
        <button role="tab" aria-selected={section === 'deleted'} onClick={() => go('deleted')}
          className={`ml-auto rounded-btn px-3 py-2 text-xs ${section === 'deleted' ? 'bg-gray-200 text-heading' : 'text-muted hover:text-body'}`}>
          Deleted ({counts.deleted})
        </button>
      </div>
      <div className="grid gap-2 md:grid-cols-2">
        <Select value={filter.type} onChange={(e) => setFilter({ ...filter, type: e.target.value })} options={options(types, 'All event types')} />
        <Select value={filter.severity} onChange={(e) => setFilter({ ...filter, severity: e.target.value })} options={options(['high', 'medium', 'low'], 'All severities')} />
      </div>
      <Notice error={action.error} />
      <h2 className="text-base font-semibold text-heading">{current?.title ?? 'Deleted alerts'}</h2>
      {section === 'deleted' && <p className="text-xs text-muted">Deleted alerts are archived, not erased. Choose Keep to bring one back.</p>}
      <Loaded {...state}>{(d) => (
        <Table head={['Time', 'Student', 'Assessment', 'Event', 'Severity', section === 'reviewed' ? 'Review' : section === 'deleted' ? 'Status' : 'Review', 'Keep / Delete']}
          empty={current?.empty ?? 'No deleted alerts.'}
          rows={d.events.map((e: any) => [formatDateTime(e.timestamp), <span>{e.name}<br /><span className="text-xs text-muted">{e.register_no ?? '-'} · {e.department ?? '-'}</span></span>,
            e.attempt_id ? <button className="text-primary underline" onClick={() => setParams({ section, attempt: e.attempt_id })}>{e.assessment} #{e.attempt_no}</button>
              : `${e.assessment} (blocked before start)`,
            label(e.type), <Badge variant={e.severity === 'high' ? 'danger' : e.severity === 'medium' ? 'warning' : 'default'}>{e.severity}</Badge>,
            section === 'deleted' ? <Badge>Deleted</Badge>
              : e.reviewed ? (
                <span className="flex flex-col gap-1">
                  <span className="text-xs">{e.reviewer_note || 'Reviewed'}</span>
                  <Button size="sm" variant="secondary" onClick={() => act(e.id, 'unreview')}>Mark as Not Reviewed</Button>
                </span>
              ) : (
                <span className="flex min-w-60 gap-1">
                  <Input placeholder="Note (optional)" value={notes[e.id] ?? ''} onChange={(ev) => setNotes({ ...notes, [e.id]: ev.target.value })} />
                  <Button size="sm" onClick={() => act(e.id, 'review', { note: notes[e.id] ?? '' })}>Mark as Reviewed</Button>
                </span>
              ),
            <span className="inline-flex overflow-hidden rounded-btn border border-border" role="group" aria-label="Keep or delete">
              <button className={`px-3 py-1 text-xs ${section !== 'deleted' ? 'bg-success-light font-semibold text-success' : 'bg-white text-body hover:bg-gray-50'}`}
                aria-pressed={section !== 'deleted'} onClick={() => section === 'deleted' && act(e.id, 'keep')}>Keep</button>
              <button className={`border-l border-border px-3 py-1 text-xs ${section === 'deleted' ? 'bg-red-100 font-semibold text-danger' : 'bg-white text-body hover:bg-red-50'}`}
                aria-pressed={section === 'deleted'}
                onClick={() => section !== 'deleted' && window.confirm('Delete this alert? It is archived and can be restored from Deleted.') && act(e.id, 'delete')}>Delete</button>
            </span>])} />
      )}</Loaded>
      <Modal open={!!attempt} onClose={() => setParams({ section })} title="Attempt timeline" size="lg">
        {attempt && <Timeline id={attempt} />}
      </Modal>
    </Page>
  )
}

function Timeline({ id }: { id: string }) {
  const state = useLoad(`/admin/proctoring/attempts/${id}`)
  return (
    <Loaded {...state}>{(d) => (
      <div className="max-h-[65vh] overflow-y-auto text-sm">
        <p className="mb-3">
          {d.events[0]?.name ?? ''} · camera {d.attempt.camera_status} · score {d.attempt.score ?? '-'} ·
          integrity points {d.integrity_points} <Badge variant={d.flagged ? 'danger' : 'success'}>{d.flagged ? 'Flagged' : 'Below flag level'}</Badge>
        </p>
        <ol className="space-y-2 border-l-2 border-border pl-4">
          <li className="text-muted">Started {formatDateTime(d.attempt.started_at)}</li>
          {d.events.map((e: any) => (
            <li key={e.id}><b>{formatDateTime(e.timestamp)}</b> · {label(e.type)} ({e.severity}){e.reviewer_note && ` · note: ${e.reviewer_note}`}</li>
          ))}
          {d.attempt.submitted_at && <li className="text-muted">Submitted {formatDateTime(d.attempt.submitted_at)}</li>}
        </ol>
      </div>
    )}</Loaded>
  )
}
