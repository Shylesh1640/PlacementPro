import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '../../lib/api'
import { useProctoring } from '../../lib/proctor'
import { cn, formatDateTime, label } from '../../lib/utils'
import { Badge, Button, Card, CardTitle, Modal, ProgressBar } from '../../components/ui'
import { Empty, Loaded, Notice, Page, Spinner, useAction, useLoad } from '../../components/common'

/** The camera stream is handed from the consent dialog to the test page. */
let cameraStream: MediaStream | null = null
const stopCamera = () => {
  cameraStream?.getTracks().forEach((t) => t.stop())
  cameraStream = null
}

export function Assessments() {
  const state = useLoad('/student/assessments')
  const navigate = useNavigate()
  const [chosen, setChosen] = useState<any>(null)
  const { busy, error, run } = useAction()

  const begin = () => run(async () => {
    stopCamera()
    try {
      cameraStream = await navigator.mediaDevices.getUserMedia({ video: { width: 320, height: 240 } })
    } catch {
      cameraStream = null
    }
    await document.documentElement.requestFullscreen?.().catch(() => {})
    try {
      const { attempt_id } = await api.post(`/student/assessments/${chosen.category}/start`,
        { camera: cameraStream ? 'granted' : 'denied' })
      navigate(`/student/assessments/${attempt_id}`)
    } catch (e) {
      stopCamera()
      if (document.fullscreenElement) await document.exitFullscreen().catch(() => {})
      throw e
    }
  })

  return (
    <Page title="Assessments" subtitle="Aptitude, programming and communication">
      <Loaded {...state}>{(data) => (
        <>
          <p className="text-sm text-body">Your <b>{data.score_policy}</b> attempt in each category counts towards readiness.</p>
          <div className="grid gap-4 lg:grid-cols-3">
            {data.assessments.length === 0 && <Empty>No assessments are active.</Empty>}
            {data.assessments.map((a: any) => (
              <Card key={a.id}>
                <CardTitle>{a.title}</CardTitle>
                <p className="mb-3 text-sm text-muted">{a.num_questions} questions · {a.duration_min} minutes</p>
                <Button onClick={() => setChosen(a)}>
                  {a.attempts.some((t: any) => t.status === 'in_progress') ? 'Resume test'
                    : a.attempts.length ? 'Reattempt test' : 'Start test'}
                </Button>
                <ul className="mt-3 space-y-1 text-sm text-body">
                  {a.attempts.map((t: any) => (
                    <li key={t.id} className="flex justify-between">
                      <span>Attempt {t.attempt_no}{t.submitted_at && ` · ${formatDateTime(t.submitted_at)}`}</span>
                      <b>{t.status === 'submitted' ? `${t.score}%` : 'In progress'}</b>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
          <Modal open={!!chosen} onClose={() => setChosen(null)} title={`Before you start: ${chosen?.title ?? ''}`} size="lg">
            <ul className="list-disc space-y-1 pl-5 text-sm text-body">
              <li>The test is proctored. Your camera is used to count faces (none, or more than one, is flagged).</li>
              <li>Video is processed only in this browser. No frame is recorded or uploaded.</li>
              <li>Tab or window switching, leaving full screen, and copy or paste are logged with the time.</li>
              <li>Alerts are reviewed by the placement team. They are not proof of malpractice.</li>
              <li>{data.proctoring.camera_required ? 'A camera is required: without it the test will not start.'
                : 'If you refuse the camera you may continue, but that is recorded.'}</li>
            </ul>
            <div className="mt-4"><Notice error={error} /></div>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setChosen(null)}>Cancel</Button>
              <Button loading={busy} onClick={begin}>I agree, allow camera and start</Button>
            </div>
          </Modal>
        </>
      )}</Loaded>
    </Page>
  )
}

export function TakeAssessment() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [paper, setPaper] = useState<any>(null)
  const [result, setResult] = useState<any>(null)
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const [index, setIndex] = useState(0)
  const [seconds, setSeconds] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [warning, setWarning] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const answersRef = useRef(answers)
  answersRef.current = answers
  const done = useRef(false)
  const mounted = useRef(false)

  // Turn the camera off when the page is left. Deferred, because React re-runs effects once in development.
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      setTimeout(() => { if (!mounted.current) stopCamera() })
    }
  }, [])

  useEffect(() => {
    done.current = false
    api.get(`/student/attempts/${id}`).then((data) => {
      if (data.attempt.status === 'submitted') return setResult(data)
      setPaper(data)
      setSeconds(data.seconds_left)
      setAnswers(Object.fromEntries(data.questions.filter((q: any) => q.selected).map((q: any) => [q.id, q.selected])))
    }).catch((e) => setError(e.message))
  }, [id])

  const report = useCallback((type: string) => {
    if (done.current) return
    setWarning(`${label(type)} was recorded.`)
    api.post(`/student/attempts/${id}/events`, { type }).catch(() => {})
  }, [id])

  const { videoRef, faces, modelError } = useProctoring({
    stream: cameraStream,
    debounceSeconds: paper?.proctoring.debounce_seconds ?? 3,
    onEvent: report,
    active: !!paper && !result,
  })

  const submit = useCallback(async (auto = false) => {
    if (done.current) return
    done.current = true
    setSubmitting(true)
    try {
      const data = await api.post(`/student/attempts/${id}/submit`, { answers: answersRef.current, auto })
      setResult({ attempt: { score: data.score, auto_submitted: auto }, topic_scores: data.topic_scores })
      stopCamera()
      if (document.fullscreenElement) await document.exitFullscreen().catch(() => {})
    } catch (e) {
      done.current = false
      setError((e as Error).message)
    } finally {
      setSubmitting(false)
    }
  }, [id])

  useEffect(() => {
    if (!paper || result) return
    const deadline = Date.now() + paper.seconds_left * 1000
    const timer = window.setInterval(() => {
      const left = Math.max(0, Math.round((deadline - Date.now()) / 1000))
      setSeconds(left)
      if (left === 0) submit(true)
    }, 1000)
    return () => window.clearInterval(timer)
  }, [paper, result, submit])

  const choose = (questionId: number, key: string) => {
    setAnswers((a) => ({ ...a, [questionId]: key }))
    api.put(`/student/attempts/${id}/answers`, { answers: { [questionId]: key } }).catch((e) => setError(e.message))
  }

  if (result) {
    return (
      <Page title="Test submitted" subtitle={result.attempt.auto_submitted ? 'Submitted automatically when time ran out.' : undefined}>
        <Card>
          <p className="text-3xl font-bold text-heading">{result.attempt.score}%</p>
          <div className="mt-4 space-y-2">
            {Object.entries(result.topic_scores as Record<string, any>).map(([topic, t]) => (
              <ProgressBar key={topic} value={t.correct} max={t.total} label={`${topic} (${t.correct}/${t.total})`} />
            ))}
          </div>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button onClick={() => navigate('/student/training')}>View skill gaps and training</Button>
            <Button variant="secondary" onClick={() => navigate('/student/assessments')}>Back to assessments</Button>
          </div>
        </Card>
      </Page>
    )
  }
  if (!paper) return error ? <Notice error={error} /> : <Spinner />

  const q = paper.questions[index]
  const total = paper.questions.length
  const answered = Object.keys(answers).length
  const clock = `${Math.floor((seconds ?? 0) / 60)}:${String((seconds ?? 0) % 60).padStart(2, '0')}`

  return (
    <Page title={paper.attempt.title} subtitle={`Attempt ${paper.attempt.attempt_no} · ${answered} of ${total} answered`}
      actions={<Badge variant={(seconds ?? 0) < 60 ? 'danger' : 'primary'} className="text-base">{clock}</Badge>}>
      <Notice error={error || modelError} />
      {warning && <div role="status" className="rounded-btn border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">{warning}</div>}
      <div className="grid gap-4 lg:grid-cols-[1fr_260px]">
        <Card>
          <p className="mb-1 text-xs text-muted">Question {index + 1} of {total}</p>
          <p className="mb-4 select-none whitespace-pre-wrap font-medium text-heading">{q.question}</p>
          <div className="space-y-2" role="radiogroup">
            {q.options.map((o: any, i: number) => (
              <button key={o.key} role="radio" aria-checked={answers[q.id] === o.key} onClick={() => choose(q.id, o.key)}
                className={cn('flex w-full select-none gap-3 rounded-btn border px-3 py-2 text-left text-sm',
                  answers[q.id] === o.key ? 'border-primary bg-primary-tint' : 'border-border hover:bg-gray-50')}>
                <b>{'ABCD'[i]}</b><span>{o.text}</span>
              </button>
            ))}
          </div>
          <div className="mt-5 flex justify-between">
            <Button variant="secondary" disabled={index === 0} onClick={() => setIndex(index - 1)}>Previous</Button>
            {index < total - 1
              ? <Button onClick={() => setIndex(index + 1)}>Next</Button>
              : <Button loading={submitting} onClick={() => submit()}>Submit test</Button>}
          </div>
        </Card>
        <div className="space-y-4">
          <Card>
            {cameraStream ? (
              <>
                <video ref={videoRef} muted playsInline className="w-full rounded-btn bg-black" />
                <p className="mt-2 text-xs text-muted">Faces detected: {faces ?? 'starting…'}</p>
              </>
            ) : <p className="text-sm text-warning">Camera is off. This has been recorded.</p>}
          </Card>
          <Card>
            <div className="grid grid-cols-5 gap-2">
              {paper.questions.map((item: any, i: number) => (
                <button key={item.id} onClick={() => setIndex(i)} aria-label={`Question ${i + 1}`}
                  className={cn('h-8 rounded text-xs', answers[item.id] ? 'bg-primary text-white' : 'bg-gray-100 text-body',
                    i === index && 'ring-2 ring-primary ring-offset-1')}>{i + 1}</button>
              ))}
            </div>
            <Button className="mt-3 w-full" variant="secondary" loading={submitting} onClick={() => submit()}>Submit test</Button>
          </Card>
        </div>
      </div>
    </Page>
  )
}
