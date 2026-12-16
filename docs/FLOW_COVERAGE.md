# Flow diagram coverage

Status key: **Done** = exercised, with the evidence named. `E2E` = `npm run e2e`, `T` = `npm test`,
`UI` = clicked through in a browser on a clean copy of the project.

API paths omit the `/api` prefix.

## Entry and AI lane

| Diagram item | Page/route | API endpoint | DB tables | Status |
|---|---|---|---|---|
| Start, user login / register | `/login`, `/register` | `POST auth/login`, `auth/register-recruiter`, `auth/change-password` | users | Done (E2E, T, UI). Students are created by the admin, not self-registered |
| Select role | `/login` role selector | `POST auth/login` | users | Done (E2E, UI) |
| AI System (automated processing) | no page: runs on submit, save and job activation | `services/pipeline.py` | skill_gaps, recommendations, readiness_scores, job_matches, notifications | Done (E2E) |
| Database (SQLite) | | `schema.sql` | all | Done (T: fresh database holds only admin, questions, resources, settings) |

## Student steps

| Diagram item | Page/route | API endpoint | DB tables | Status |
|---|---|---|---|---|
| 1. Registration and profile | `/admin/students`, first-login wizard | `POST admin/students`, `admin/students/csv`, `GET student/onboarding` | users, student_profiles | Done (E2E, T, UI) |
| 2. Placement information | wizard, `/student/profile` | `PUT student/onboarding`, `POST .../resume`, `.../complete`, `GET student/profile-score[/report.pdf]` | student_onboarding | Done (E2E, T, UI) |
| 3. Online assessments | `/student/assessments[/:id]` | `POST student/assessments/:category/start`, `PUT/POST student/attempts/:id/...` | assessments, questions, attempts, attempt_answers | Done (E2E, T, UI) |
| 4. AI-assisted proctoring | test page | `POST student/attempts/:id/events` | proctor_events | Done (UI: BlazeFace counted 1, 0 and 2 faces from a simulated camera; tab switch and copy logged). Not tried with a physical webcam |
| 5. Automatic evaluation | result screen | `POST student/attempts/:id/submit` | attempts, attempt_answers | Done (E2E, T) |
| 6. ML readiness prediction | dashboard | `ml/readiness_model.py` | readiness_scores | Done (E2E). Locally trained model |
| 7. Readiness score and category | `/student`, `/admin` | `GET student/dashboard`, `admin/dashboard` | readiness_scores | Done (E2E, T, UI) |
| 8. Skill gap analysis | `/student/training` | `GET student/skill-gaps` | skill_gaps | Done (E2E, UI) |
| 9. Training recommendations | `/student/training` | `GET student/recommendations`, `POST .../:id/watched` | learning_resources, recommendations | Done (E2E, T, UI: embedded players and Reattempt button) |
| 10. Eligibility check | `/student/jobs`, `/admin/approvals` | `scoring/eligibility.py` | job_matches, job_descriptions | Done (E2E, T, UI) |
| 11. AI job matching | `/student/jobs` | `GET student/jobs`, `POST admin/matching/run` | job_matches | Done (E2E, T, UI) |
| 12. Placement review and approval | `/admin/approvals` | `GET admin/matches`, `POST admin/matches/:id/approve or reject` | job_matches, proctor_events | Done (E2E, UI approve) |
| Not approved: retrain and re-assess (to steps 3 and 9) | dashboard banner, `/student/training` | `POST admin/matches/:id/reject` | job_matches, recommendations, notifications | Done (E2E) |
| 13. Company connection | `/recruiter/candidates` | set by approval; `GET recruiter/candidates` | job_matches.connected_at | Done (E2E) |
| 14. Interview scheduling | `/admin/interviews` | `POST/PUT admin/interviews` | interviews | Done (E2E, UI) |
| Interview notification | bell, `/student/interviews` | `GET notifications`, `student/interviews` | notifications | Done in-app (E2E). Email path not tested: no SMTP server |
| 15. Interview and placement tracking | `/admin/interviews` | `POST admin/interviews/:id/status` | interviews | Done (E2E, UI) |
| 16. Reports and analytics | `/admin/reports`, student pages | `GET admin/reports/departments[.csv,.pdf]`, `.../students/:id/report.pdf`, `student/report.pdf` | all of the above | Done (E2E; UI student report) |
| Proctoring alerts review | `/admin/proctoring` | `GET admin/proctoring/events`, `.../attempts/:id`, `POST .../review` | proctor_events | Done (E2E, T, UI) |
| End | | | | |

## Administrator functions

| Diagram item | Page/route | API endpoint | DB tables | Status |
|---|---|---|---|---|
| Manage students | `/admin/students[/:id]` | `admin/students...` | users, student_profiles | Done (E2E, T, UI) |
| Question banks | `/admin/questions` | `admin/questions...` | questions | Done (T: protection and deactivate; UI loads) |
| Assessment criteria | `/admin/questions`, `/admin/settings` | `PUT admin/assessments/:id`, `admin/settings/assessment` | assessments, settings | Done (UI: settings saved) |
| Proctoring rules and weightings | `/admin/settings` | `PUT admin/settings/proctoring` | settings | Done (T, UI) |
| Companies and job descriptions | `/admin/jobs`, `/recruiter`, `/recruiter/jobs` | `admin/companies`, `admin/jobs`, `recruiter/company`, `recruiter/jobs` | companies, job_descriptions | Done (E2E recruiter submit and admin activate) |
| Matching parameters | `/admin/settings` | `PUT admin/settings/matching` | settings | Done (UI) |
| Interview schedules | `/admin/interviews` | `admin/interviews` | interviews | Done (E2E, UI) |
| Reports | `/admin/reports` | `admin/reports/...` | | Done (E2E) |
| Permissions | `/admin/permissions` | `GET admin/users`, `POST admin/users/:id/status`, `.../reset-password` | users | Done (T: role guards, disable and password reset; UI loads) |
| Recruiter verification | `/admin/recruiters` | `POST admin/recruiters/:id/approve or reject` | recruiter_profiles | Done (E2E, T) |
