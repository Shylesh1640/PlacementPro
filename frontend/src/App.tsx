import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import {
  BarChart3, BookOpen, Briefcase, Building2, Calendar, CheckSquare, FileQuestion, Home, KeyRound, ShieldAlert,
  SlidersHorizontal, Sparkles, User, UserCheck, Users,
} from 'lucide-react'
import { AuthProvider, useAuth } from './lib/auth'
import { Layout, type NavItem } from './components/Layout'
import { Spinner } from './components/common'
import { ChangePassword, Login, RegisterRecruiter } from './pages/auth'
import { ForgotEmail, ForgotPassword, StudentSignup } from './pages/recover'
import { OnboardingWizard, Profile } from './pages/student/Onboarding'
import { Assessments, TakeAssessment } from './pages/student/Assessments'
import { Interviews as MyInterviews, Jobs as MyJobs, StudentDashboard, Training } from './pages/student/Portal'
import { AwaitingVerification, Candidates, RecruiterDashboard, RecruiterJobs } from './pages/recruiter'
import { StudentDetail, Students } from './pages/admin/Students'
import { Approvals, Interviews, Jobs, Recruiters } from './pages/admin/Placement'
import { Proctoring, Questions } from './pages/admin/Content'
import { AdminDashboard, Model, Reports } from './pages/admin/Insights'
import { Permissions, Settings } from './pages/admin/Settings'

const icon = (Icon: typeof Home) => <Icon size={16} />
const item = (label: string, path: string, Icon: typeof Home): NavItem => ({ label, path, icon: icon(Icon) })

const STUDENT_NAV = [
  item('Dashboard', '/student', Home), item('My profile', '/student/profile', User),
  item('Assessments', '/student/assessments', FileQuestion), item('Skills and training', '/student/training', BookOpen),
  item('Job matches', '/student/jobs', Briefcase), item('Interviews', '/student/interviews', Calendar),
]
const RECRUITER_NAV = [
  item('Company', '/recruiter', Building2), item('Jobs', '/recruiter/jobs', Briefcase),
  item('Candidates', '/recruiter/candidates', Users),
]
const ADMIN_NAV = [
  item('Dashboard', '/admin', Home), item('Students', '/admin/students', Users),
  item('Recruiters', '/admin/recruiters', UserCheck), item('Companies and jobs', '/admin/jobs', Briefcase),
  item('Question bank', '/admin/questions', FileQuestion), item('Proctoring alerts', '/admin/proctoring', ShieldAlert),
  item('Approvals', '/admin/approvals', CheckSquare), item('Interviews', '/admin/interviews', Calendar),
  item('Reports', '/admin/reports', BarChart3), item('Readiness model', '/admin/model', Sparkles),
  item('Settings', '/admin/settings', SlidersHorizontal), item('Permissions', '/admin/permissions', KeyRound),
]

/** Frontend guard. The server enforces the same rules on every endpoint. */
function AppRoutes() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<RegisterRecruiter />} />
        <Route path="/signup" element={<StudentSignup />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/forgot-email" element={<ForgotEmail />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )
  }
  if (user.must_change_password) return <ChangePassword />
  if (user.role === 'student' && !user.onboarding_completed) return <OnboardingWizard />
  if (user.role === 'recruiter' && user.status !== 'active') return <AwaitingVerification />

  return (
    <Routes>
      {user.role === 'student' && (
        <Route path="/student" element={<Layout items={STUDENT_NAV} />}>
          <Route index element={<StudentDashboard />} />
          <Route path="profile" element={<Profile />} />
          <Route path="assessments" element={<Assessments />} />
          <Route path="assessments/:id" element={<TakeAssessment />} />
          <Route path="training" element={<Training />} />
          <Route path="jobs" element={<MyJobs />} />
          <Route path="interviews" element={<MyInterviews />} />
        </Route>
      )}
      {user.role === 'recruiter' && (
        <Route path="/recruiter" element={<Layout items={RECRUITER_NAV} />}>
          <Route index element={<RecruiterDashboard />} />
          <Route path="jobs" element={<RecruiterJobs />} />
          <Route path="candidates" element={<Candidates />} />
        </Route>
      )}
      {user.role === 'admin' && (
        <Route path="/admin" element={<Layout items={ADMIN_NAV} />}>
          <Route index element={<AdminDashboard />} />
          <Route path="students" element={<Students />} />
          <Route path="students/:id" element={<StudentDetail />} />
          <Route path="recruiters" element={<Recruiters />} />
          <Route path="jobs" element={<Jobs />} />
          <Route path="companies" element={<Navigate to="/admin/jobs" replace />} />
          <Route path="questions" element={<Questions />} />
          <Route path="proctoring" element={<Proctoring />} />
          <Route path="approvals" element={<Approvals />} />
          <Route path="interviews" element={<Interviews />} />
          <Route path="reports" element={<Reports />} />
          <Route path="model" element={<Model />} />
          <Route path="settings" element={<Settings />} />
          <Route path="permissions" element={<Permissions />} />
        </Route>
      )}
      <Route path="*" element={<Navigate to={`/${user.role}`} replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  )
}
