import { Link } from 'react-router-dom'
import { CheckCircle2, Circle } from 'lucide-react'
import { label, readinessVariant } from '../../lib/utils'
import { Badge, Card, ProgressBar } from '../../components/ui'

const CATEGORIES = ['aptitude', 'programming', 'communication']
const RING: Record<string, string> = { Ready: '#16A34A', 'Needs Improvement': '#F59E0B', 'At Risk': '#EF4444' }

/** Readiness at a glance: the score ring, the category, and the four parts it is built from. */
export function ReadinessCard({ data }: { data: any }) {
  const { readiness, category_scores: scores, remaining_assessments: remaining, profile_score: profile } = data
  const done = CATEGORIES.length - remaining.length
  const radius = 52
  const length = 2 * Math.PI * radius
  const fill = readiness ? (readiness.final_score / 100) * length : 0
  return (
    <Card>
      <div className="flex flex-col items-center gap-6 md:flex-row">
        <div className="relative h-36 w-36 flex-shrink-0" role="img"
          aria-label={readiness ? `Readiness score ${readiness.final_score} out of 100` : 'Readiness score not available yet'}>
          <svg viewBox="0 0 120 120" className="h-full w-full -rotate-90">
            <circle cx="60" cy="60" r={radius} fill="none" stroke="#EEF0FF" strokeWidth="11" />
            {readiness && <circle cx="60" cy="60" r={radius} fill="none" stroke={RING[readiness.category]} strokeWidth="11"
              strokeLinecap="round" strokeDasharray={`${fill} ${length}`} />}
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-3xl font-bold text-heading">{readiness ? readiness.final_score : '—'}</span>
            <span className="text-xs text-muted">out of 100</span>
          </div>
        </div>

        <div className="text-center md:w-56 md:text-left">
          <h2 className="text-base font-semibold text-heading">Placement Readiness Score</h2>
          {readiness ? (
            <>
              <Badge variant={readinessVariant(readiness.category)} className="mt-2 text-sm">{readiness.category}</Badge>
              <p className="mt-2 text-xs text-muted">80 and above Ready · 60 to 79 Needs Improvement · below 60 At Risk</p>
            </>
          ) : (
            <>
              <p className="mt-2 text-sm text-body">{done} of {CATEGORIES.length} assessments completed. Your score appears after all three.</p>
              <Link to="/student/assessments" className="mt-3 inline-block rounded-btn bg-primary px-4 py-2 text-sm font-medium text-white hover:bg-primary-hover">
                Take assessments
              </Link>
            </>
          )}
        </div>

        <div className="w-full flex-1 space-y-3">
          <ProgressBar value={profile.score} label="Profile" />
          {CATEGORIES.map((c) => scores[c] !== undefined ? (
            <div key={c} className="flex items-center gap-2">
              <CheckCircle2 size={16} className="flex-shrink-0 text-success" />
              <ProgressBar value={scores[c]} label={label(c)} />
            </div>
          ) : (
            <p key={c} className="flex items-center gap-2 text-sm text-muted"><Circle size={16} />{label(c)}: not taken</p>
          ))}
        </div>
      </div>
    </Card>
  )
}
