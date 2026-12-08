import { db, uuid, now, toDbValue } from './db.mjs'
import { hashPassword } from './auth.mjs'

const PASSWORD = 'PlacementPro@2026'

function insertRow(table, row) {
  const keys = Object.keys(row)
  const sql = `insert into ${table} (${keys.join(',')}) values (${keys.map(() => '?').join(',')})`
  db.prepare(sql).run(...keys.map(k => toDbValue(table, k, row[k])))
  return row.id
}

function ensureUser(email, fullName, role) {
  const existing = db.prepare('select * from auth_users where email = ?').get(email)
  if (existing) return existing.id
  const id = uuid()
  const ts = now()
  db.prepare(
    `insert into auth_users (id, email, password_hash, user_metadata, created_at, updated_at)
     values (?, ?, ?, ?, ?, ?)`
  ).run(id, email, hashPassword(PASSWORD), JSON.stringify({ full_name: fullName, role }), ts, ts)
  db.prepare(
    `insert into profiles (id, email, full_name, role, created_at, updated_at) values (?, ?, ?, ?, ?, ?)`
  ).run(id, email, fullName, role, ts, ts)
  return id
}

function ensureSkill(name, category = 'technical') {
  const existing = db.prepare('select id from skills where name = ?').get(name)
  if (existing) return existing.id
  const id = uuid()
  db.prepare('insert into skills (id, name, category) values (?, ?, ?)').run(id, name, category)
  return id
}

const STUDENTS = [
  { name: 'Rahul Sharma', email: 'rahul.sharma@student.placementpro.dev', sid: 'CS21001', dept: 'Computer Science', cgpa: 8.5, t10: 92, t12: 88, bl: 0, rs: 92.5, rSt: 'placement_ready', pSt: 'placed', proc: 'normal', skills: ['Python', 'Java', 'Data Structures', 'System Design', 'React', 'Node.js', 'SQL'] },
  { name: 'Priya Mehta', email: 'priya.mehta@student.placementpro.dev', sid: 'IT21002', dept: 'Information Technology', cgpa: 7.8, t10: 86, t12: 82, bl: 1, rs: 75, rSt: 'needs_improvement', pSt: 'interview_scheduled', proc: 'review_required', skills: ['Python', 'Machine Learning', 'Data Analysis', 'SQL'] },
  { name: 'Arjun Nair', email: 'arjun.nair@student.placementpro.dev', sid: 'EC21003', dept: 'Electronics', cgpa: 9.1, t10: 95, t12: 93, bl: 0, rs: 88, rSt: 'placement_ready', pSt: 'matched', proc: 'normal', skills: ['C++', 'Data Structures', 'Python'] },
  { name: 'Sneha Patel', email: 'sneha.patel@student.placementpro.dev', sid: 'CS21004', dept: 'Computer Science', cgpa: 6.5, t10: 74, t12: 70, bl: 2, rs: 55, rSt: 'at_risk', pSt: 'assessment_completed', proc: 'flagged', skills: ['Java', 'JavaScript'] },
  { name: 'Karthik Rajan', email: 'karthik.rajan@student.placementpro.dev', sid: 'ME21005', dept: 'Mechanical', cgpa: 7.2, t10: 82, t12: 78, bl: 0, rs: 68, rSt: 'needs_improvement', pSt: 'matched', proc: 'normal', skills: ['Python', 'Problem Solving'] },
  { name: 'Aisha Khan', email: 'aisha.khan@student.placementpro.dev', sid: 'IT21006', dept: 'Information Technology', cgpa: 8.9, t10: 94, t12: 91, bl: 0, rs: 91, rSt: 'placement_ready', pSt: 'interview_scheduled', proc: 'normal', skills: ['Python', 'Machine Learning', 'Docker', 'SQL'] },
  { name: 'Vikram Singh', email: 'vikram.singh@student.placementpro.dev', sid: 'CS21007', dept: 'Computer Science', cgpa: 7.4, t10: 80, t12: 76, bl: 1, rs: 72, rSt: 'needs_improvement', pSt: 'matched', proc: 'normal', skills: ['Java', 'SQL', 'Node.js'] },
  { name: 'Divya Reddy', email: 'divya.reddy@student.placementpro.dev', sid: 'EC21008', dept: 'Electronics', cgpa: 8.2, t10: 89, t12: 85, bl: 0, rs: 83, rSt: 'placement_ready', pSt: 'matched', proc: 'normal', skills: ['Python', 'C++', 'Problem Solving'] },
  { name: 'Rohan Gupta', email: 'rohan.gupta@student.placementpro.dev', sid: 'CS21009', dept: 'Computer Science', cgpa: 6.9, t10: 76, t12: 72, bl: 3, rs: 50, rSt: 'at_risk', pSt: 'pending', proc: 'review_required', skills: ['JavaScript', 'React'] },
  { name: 'Meera Iyer', email: 'meera.iyer@student.placementpro.dev', sid: 'IT21010', dept: 'Information Technology', cgpa: 9.3, t10: 97, t12: 95, bl: 0, rs: 95, rSt: 'placement_ready', pSt: 'placed', proc: 'normal', skills: ['Python', 'Machine Learning', 'SQL', 'Docker'] },
]

const PARTNERS = [
  { name: 'Google Recruiter', email: 'recruit@google.placementpro.dev', company: 'Google', industry: 'Technology', website: 'google.com' },
  { name: 'Microsoft HR', email: 'recruit@microsoft.placementpro.dev', company: 'Microsoft', industry: 'Technology', website: 'microsoft.com' },
  { name: 'TCS Campus Team', email: 'recruit@tcs.placementpro.dev', company: 'TCS', industry: 'IT Services', website: 'tcs.com' },
  { name: 'Infosys Campus', email: 'recruit@infosys.placementpro.dev', company: 'Infosys', industry: 'IT Services', website: 'infosys.com' },
  { name: 'Wipro Technologies', email: 'recruit@wipro.placementpro.dev', company: 'Wipro', industry: 'IT Services', website: 'wipro.com' },
]

const JOBS = [
  { co: 'Google', title: 'Software Development Engineer', skills: ['Data Structures', 'System Design', 'Problem Solving', 'Python'], minCgpa: 7.5, maxBl: 0, loc: 'Bangalore', mode: 'hybrid' },
  { co: 'Google', title: 'Data Engineer', skills: ['Python', 'SQL', 'Data Analysis'], minCgpa: 7, maxBl: 0, loc: 'Hyderabad', mode: 'on-site' },
  { co: 'Microsoft', title: 'Software Engineer', skills: ['Python', 'Machine Learning', 'SQL'], minCgpa: 7, maxBl: 1, loc: 'Hyderabad', mode: 'hybrid' },
  { co: 'Microsoft', title: 'Cloud Solutions Engineer', skills: ['Docker', 'Python', 'System Design'], minCgpa: 7.5, maxBl: 0, loc: 'Bangalore', mode: 'hybrid' },
  { co: 'TCS', title: 'Systems Engineer', skills: ['Java', 'Communication', 'SQL'], minCgpa: 6.5, maxBl: 2, loc: 'Chennai', mode: 'on-site' },
  { co: 'TCS', title: 'Digital Transformation Consultant', skills: ['Java', 'Node.js', 'SQL'], minCgpa: 6.5, maxBl: 2, loc: 'Pune', mode: 'hybrid' },
  { co: 'Infosys', title: 'Technology Analyst', skills: ['Java', 'SQL', 'Problem Solving'], minCgpa: 6.5, maxBl: 2, loc: 'Mysore', mode: 'on-site' },
  { co: 'Wipro', title: 'Project Engineer', skills: ['Python', 'Java', 'SQL'], minCgpa: 6.5, maxBl: 2, loc: 'Bangalore', mode: 'on-site' },
]

const MATCHES = [
  ['rahul.sharma@student.placementpro.dev', 'Google:Software Development Engineer', 95, ['Data Structures', 'System Design', 'Python'], ['Go']],
  ['rahul.sharma@student.placementpro.dev', 'TCS:Systems Engineer', 92, ['Java', 'Communication', 'SQL'], []],
  ['rahul.sharma@student.placementpro.dev', 'Microsoft:Software Engineer', 88, ['Python'], ['Azure', 'C#']],
  ['priya.mehta@student.placementpro.dev', 'Microsoft:Software Engineer', 82, ['Python', 'Machine Learning'], ['Azure']],
  ['priya.mehta@student.placementpro.dev', 'Infosys:Technology Analyst', 78, ['Python', 'SQL'], ['Java']],
  ['arjun.nair@student.placementpro.dev', 'TCS:Systems Engineer', 85, ['Java', 'Data Structures'], []],
  ['aisha.khan@student.placementpro.dev', 'Google:Software Development Engineer', 90, ['Python', 'Data Structures'], ['System Design']],
  ['aisha.khan@student.placementpro.dev', 'Microsoft:Software Engineer', 94, ['Python', 'Machine Learning'], ['C#']],
  ['meera.iyer@student.placementpro.dev', 'Microsoft:Software Engineer', 96, ['Python', 'Machine Learning'], ['C#']],
  ['meera.iyer@student.placementpro.dev', 'Google:Data Engineer', 91, ['Python', 'SQL'], []],
  ['vikram.singh@student.placementpro.dev', 'TCS:Systems Engineer', 84, ['Java', 'SQL'], []],
  ['divya.reddy@student.placementpro.dev', 'Wipro:Project Engineer', 79, ['Python'], ['Java']],
  ['karthik.rajan@student.placementpro.dev', 'Wipro:Project Engineer', 72, ['Python'], ['Java']],
]

const APPLICATIONS = [
  ['rahul.sharma@student.placementpro.dev', 'Google:Software Development Engineer', 'offered'],
  ['priya.mehta@student.placementpro.dev', 'Microsoft:Software Engineer', 'shortlisted'],
  ['aisha.khan@student.placementpro.dev', 'Google:Data Engineer', 'shortlisted'],
  ['arjun.nair@student.placementpro.dev', 'TCS:Systems Engineer', 'shortlisted'],
  ['vikram.singh@student.placementpro.dev', 'Infosys:Technology Analyst', 'under_review'],
  ['divya.reddy@student.placementpro.dev', 'Wipro:Project Engineer', 'applied'],
  ['karthik.rajan@student.placementpro.dev', 'Wipro:Project Engineer', 'applied'],
  ['meera.iyer@student.placementpro.dev', 'Microsoft:Software Engineer', 'offered'],
]

const INTERVIEWS = [
  ['rahul.sharma@student.placementpro.dev', 'Google', 'Google:Software Development Engineer', '2026-11-15T04:30:00Z', 'online', 1, 'completed', 'selected', 'https://meet.google.com/abc-defg-hij', null],
  ['priya.mehta@student.placementpro.dev', 'Microsoft', 'Microsoft:Software Engineer', '2026-11-18T08:30:00Z', 'online', 1, 'scheduled', 'pending', 'https://teams.microsoft.com/xyz', null],
  ['aisha.khan@student.placementpro.dev', 'Google', 'Google:Data Engineer', '2026-11-20T05:30:00Z', 'online', 1, 'scheduled', 'pending', 'https://meet.google.com/xyz-abcd-efg', null],
  ['arjun.nair@student.placementpro.dev', 'TCS', 'TCS:Systems Engineer', '2026-11-22T04:00:00Z', 'on_campus', 1, 'scheduled', 'pending', null, 'Main Auditorium, Block A'],
  ['meera.iyer@student.placementpro.dev', 'Microsoft', 'Microsoft:Software Engineer', '2026-11-10T04:30:00Z', 'online', 2, 'completed', 'selected', null, null],
  ['vikram.singh@student.placementpro.dev', 'Infosys', 'Infosys:Technology Analyst', '2026-11-25T09:30:00Z', 'online', 1, 'scheduled', 'pending', 'https://infosys.webex.com/meet', null],
  ['divya.reddy@student.placementpro.dev', 'Wipro', 'Wipro:Project Engineer', '2026-11-28T07:30:00Z', 'on_campus', 1, 'scheduled', 'pending', null, 'Seminar Hall, Block B'],
]

export function seedDemoData({ verbose = false } = {}) {
  const adminEmail = 'admin@placementpro.dev'
  if (db.prepare('select 1 as ok from profiles where email = ?').get(adminEmail)) {
    if (verbose) console.log('Demo data already present; skipping.')
    return false
  }

  const profileIds = {}
  profileIds[adminEmail] = ensureUser(adminEmail, 'Dr. S. Krishnamurthy', 'admin')
  for (const s of STUDENTS) profileIds[s.email] = ensureUser(s.email, s.name, 'student')
  for (const p of PARTNERS) profileIds[p.email] = ensureUser(p.email, p.name, 'partner')

  const studentIds = {}
  for (const s of STUDENTS) {
    const id = uuid()
    insertRow('students', {
      id,
      profile_id: profileIds[s.email],
      student_id: s.sid,
      department: s.dept,
      cgpa: s.cgpa,
      tenth_percent: s.t10,
      twelfth_percent: s.t12,
      backlogs: s.bl,
      readiness_score: s.rs,
      readiness_status: s.rSt,
      proctoring_status: s.proc,
      placement_status: s.pSt,
    })
    studentIds[s.email] = id

    for (const skillName of s.skills) {
      const skillId = ensureSkill(skillName)
      insertRow('student_skills', { id: uuid(), student_id: id, skill_id: skillId })
    }

    insertRow('readiness_scores', {
      id: uuid(),
      student_id: id,
      academic_score: s.cgpa * 10,
      aptitude_score: Math.min(99, s.rs + 1.5),
      programming_score: Math.min(99, s.rs - 2),
      communication_score: Math.min(99, s.rs + 3),
      internship_score: s.pSt !== 'pending' ? 100 : 30,
      projects_score: s.skills.length >= 5 ? 100 : 60,
      total_score: s.rs,
      status: s.rSt,
    })

    for (const gap of [
      ['System Design', s.rs - 8, 85, 'Study HLD/LLD patterns and distributed systems.'],
      ['Communication', s.rs + 3, 80, 'Practice professional writing and presentation skills.'],
      ['Aptitude', s.rs + 1, 80, 'Practice quantitative aptitude and logical reasoning daily.'],
      ['Programming', s.rs - 2, 80, 'Strengthen DSA fundamentals and practice LeetCode problems.'],
    ]) {
      insertRow('skill_gap_reports', {
        id: uuid(),
        student_id: id,
        skill_name: gap[0],
        current_score: Math.max(0, Math.min(100, gap[1])),
        target_score: gap[2],
        gap: Math.max(0, gap[2] - gap[1]),
        recommendation: gap[3],
      })
    }
  }

  const companyIds = {}
  for (const p of PARTNERS) {
    const id = uuid()
    insertRow('companies', {
      id,
      profile_id: profileIds[p.email],
      name: p.company,
      industry: p.industry,
      website: p.website,
      verified: 1,
      description: `${p.company} is a leading ${p.industry} company.`,
    })
    companyIds[p.company] = id
  }

  const jobIds = {}
  for (const j of JOBS) {
    const id = uuid()
    insertRow('jobs', {
      id,
      company_id: companyIds[j.co],
      title: j.title,
      description: `${j.title} role at ${j.co}.`,
      required_skills: j.skills,
      min_cgpa: j.minCgpa,
      max_backlogs: j.maxBl,
      location: j.loc,
      work_mode: j.mode,
      employment_type: 'full-time',
      is_open: 1,
    })
    jobIds[`${j.co}:${j.title}`] = id
  }

  for (const [email, jobKey, pct, matched, missing] of MATCHES) {
    const sid = studentIds[email]
    const jid = jobIds[jobKey]
    if (!sid || !jid) continue
    insertRow('job_matches', {
      id: uuid(),
      student_id: sid,
      job_id: jid,
      match_percentage: pct,
      matched_skills: matched,
      missing_skills: missing,
      eligibility_status: 'eligible',
      explanation: 'Match based on skill overlap and academic profile.',
      recommendations: missing.map(s => `Improve skills in: ${s}`),
    })
  }

  for (const [email, jobKey, status] of APPLICATIONS) {
    const sid = studentIds[email]
    const jid = jobIds[jobKey]
    if (!sid || !jid) continue
    insertRow('applications', { id: uuid(), student_id: sid, job_id: jid, status })
  }

  for (const [email, co, jobKey, sched, mode, round, status, outcome, link, location] of INTERVIEWS) {
    const sid = studentIds[email]
    const jid = jobIds[jobKey]
    const cid = companyIds[co]
    if (!sid || !jid || !cid) continue
    insertRow('interviews', {
      id: uuid(),
      student_id: sid,
      job_id: jid,
      company_id: cid,
      scheduled_at: sched,
      mode,
      round,
      status,
      outcome,
      meeting_link: link,
      location,
    })
  }

  for (const [email, co, jobKey, pkg, offer, join] of [
    ['rahul.sharma@student.placementpro.dev', 'Google', 'Google:Software Development Engineer', 32, '2026-11-20', '2027-07-01'],
    ['meera.iyer@student.placementpro.dev', 'Microsoft', 'Microsoft:Software Engineer', 28, '2026-11-15', '2027-07-15'],
  ]) {
    insertRow('placements', {
      id: uuid(),
      student_id: studentIds[email],
      job_id: jobIds[jobKey],
      company_id: companyIds[co],
      package_lpa: pkg,
      offer_date: offer,
      joining_date: join,
      status: 'accepted',
    })
  }

  // One aptitude attempt + proctoring events for a couple of students.
  const assessment = db.prepare("select id from assessments where category = 'aptitude' limit 1").get()
  if (assessment) {
    for (const [email, eventType, severity, reviewed, note] of [
      ['sneha.patel@student.placementpro.dev', 'multiple_persons', 'high', 0, null],
      ['rohan.gupta@student.placementpro.dev', 'tab_switch', 'medium', 0, null],
      ['priya.mehta@student.placementpro.dev', 'tab_switch', 'medium', 1, 'Reviewed: Checked notes briefly. Cleared.'],
      ['vikram.singh@student.placementpro.dev', 'no_face', 'medium', 1, 'Reviewed: Camera angle issue. Cleared.'],
    ]) {
      const sid = studentIds[email]
      if (!sid) continue
      const attemptId = uuid()
      insertRow('assessment_attempts', {
        id: attemptId,
        student_id: sid,
        assessment_id: assessment.id,
        status: 'submitted',
        score: 65,
        percentage: 65,
        submitted_at: now(),
      })
      insertRow('proctoring_events', {
        id: uuid(),
        attempt_id: attemptId,
        event_type: eventType,
        severity,
        reviewed,
        review_note: note,
        timestamp: now(),
      })
    }
  }

  const NOTIFS = [
    ['rahul.sharma@student.placementpro.dev', 'Congratulations! Offer Received', 'You have received an offer from Google for SDE. Package: 32 LPA', 'success'],
    ['rahul.sharma@student.placementpro.dev', '95% Job Match Found', 'You have a 95% match with Google Software Development Engineer', 'success'],
    ['priya.mehta@student.placementpro.dev', 'Interview Scheduled — Microsoft', 'Your Microsoft interview is on Nov 18 at 2:00 PM.', 'info'],
    ['aisha.khan@student.placementpro.dev', 'Interview Scheduled — Google', 'Google Data Engineer interview on Nov 20 at 11:00 AM', 'info'],
    ['meera.iyer@student.placementpro.dev', 'Placed at Microsoft!', 'Placed at Microsoft as Software Engineer. Package: 28 LPA', 'success'],
    ['admin@placementpro.dev', 'Proctoring Alert', 'High-severity alert for Sneha Patel during Aptitude Test', 'warning'],
    ['admin@placementpro.dev', 'New Company Registered', 'Wipro Technologies registered — pending verification', 'info'],
  ]
  for (const [email, title, message, type] of NOTIFS) {
    insertRow('notifications', {
      id: uuid(),
      user_id: profileIds[email],
      title,
      message,
      type,
      is_read: 0,
    })
  }

  if (verbose) console.log('Demo users and data seeded.')
  return true
}
