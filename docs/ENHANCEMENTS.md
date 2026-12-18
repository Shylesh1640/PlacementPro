# Enhancements: nine requirements

Everything here was added to the existing project (same stack, database, login system and look).
Nothing was rebuilt, and no existing feature was removed.

## 1. Bugs found and their causes

| # | Problem | Root cause | Fix |
|---|---|---|---|
| 1 | **Import CSV did not open a file dialog** for some users | The button was a `<label>` wrapping an `<input type="file">` with `display:none`. A label cannot be reached from the keyboard, and browsers and embedded views differ in whether they forward a label click to a hidden input. In the built-in browser a mouse click did reach the input, so the failure was not reproduced there; it was fixed by design | A real `<button>` now clicks an off-screen (not hidden) input |
| 2 | Importing a CSV gave only a flat list of messages, stopped at the first problem per row and could not tell duplicates inside the file | The old route reused the single-student form checks, which raise on the first error | Rows are validated together; every problem is reported per row, with duplicates found in the file and in the database |
| 3 | **The CSV template's sample row had its columns in the wrong order**, so importing the template itself failed | Found by a new test; the header and the example row were written separately | Row corrected, and a test imports the template |
| 4 | Proctoring alerts appeared on the Approvals page | The approvals query joined alert totals into each match | Removed from the API and the page |
| 5 | Individual reports could not be downloaded from the students list | There was a report endpoint and a button on each student's detail page only | Each row now has a Download PDF button |
| 6 | A student could be marked "connected" without the company agreeing | Approval set `connected_at` directly | Approval now sends a request; the connection exists only after the recruiter accepts |
| 7 | Re-saving an interview with no changes would message the student again | Every save counted as a new event | An unchanged save is ignored; each real change sends one message per channel |
| 8 | Recruiters could not schedule interviews or record results | Only the admin had those screens | Added for recruiters, sharing the admin's rules |

## 2. New and changed files

New: `backend/migrations.py`, `backend/services/delivery.py`, `interviews.py`, `students.py`,
`backend/tests/fakes.py`, `test_features.py`, `old_schema_v1.sql`, `frontend/src/pages/recover.tsx`,
`scripts/test_email.py`, `docs/ENHANCEMENTS.md`.

Changed: `backend/app.py`, `auth.py`, `db.py`, `schema.sql`, `util.py`, `routes/admin.py`, `recruiter.py`,
`student.py`, `scoring/profile_score.py`, `services/notify.py`, `reports.py`, `tests/conftest.py`,
`tests/test_app.py`, `frontend/src/App.tsx`, `pages/auth.tsx`, `pages/recruiter.tsx`,
`pages/admin/Students.tsx`, `Content.tsx`, `Placement.tsx`, `Settings.tsx`, `pages/student/Onboarding.tsx`,
`Portal.tsx`, `scripts/e2e.py`, `.env.example`, `package.json`, `README.md`, `docs/FLOW_COVERAGE.md`.

## 3. Database changes

The database now has a version (`PRAGMA user_version`, now 2). A new database is created from `schema.sql`;
an older one is upgraded in place by `backend/migrations.py` after a copy is saved to `backend/data/backups/`.
Running it twice changes nothing. Tested on a database built from the previous schema with data in it.

| Table | Change |
|---|---|
| `student_profiles` | Academic columns can be empty; added `age`, `self_registered` (table rebuilt, rows kept) |
| `proctor_events` | `deleted_at`, `deleted_by` (a deleted alert is archived, never erased) |
| `job_matches` | `connection_status` (none / requested / accepted / rejected), `connection_note`, `connection_at`, `interview_status` (Selected / Rejected), `interview_status_by`, `interview_status_at`. Existing approved matches become `accepted` |
| `interviews` | `instructions`, `created_by` |
| `password_resets` (new) | Hash of the code, expiry, tries, used. The code itself is never stored |
| `notification_deliveries` (new) | Every email or SMS: channel, recipient, status, error, attempts, unique `dedupe_key` |
| `status_history` (new) | Connection and interview status changes: old, new, who, when, note |
| `settings` | New `delivery` row (email and SMS switches, off by default) |

## 4. APIs

Student sign-up and recovery (public, rate limited): `POST /api/auth/register-student`, `forgot-password`,
`reset-password`, `forgot-email`, `recovery-help`.

Student: `PUT /api/student/details` (mobile number; academic details only for self-registered students
before onboarding). `GET /api/student/jobs` now returns `connection_status` and `interview_status`.

Admin: `GET /students/csv-template`; `POST /students/csv` (new result format);
`GET /proctoring/events?section=reviewed|not_reviewed|deleted`; `POST /proctoring/events/:id/review | unreview |
delete | keep`; `POST /matches/:id/resend`; `GET /delivery`; `POST /delivery/test | enable | :id/retry`.
Changed: `POST /matches/:id/approve` (now requests the connection), `/interviews` (instructions, accepted only),
`GET /matches` (no alerts).

Recruiter: `GET /requests`; `POST /requests/:matchId/accept | reject`; `GET /candidates/:matchId` (profile);
`GET /candidates/:matchId/resume`; `POST /candidates/:matchId/status`; `POST /interviews`; `PUT /interviews/:id`.
`GET /candidates` now lists accepted students only.

Every admin route is admin-only, every recruiter route needs a verified recruiter and the student's company.

## 5. Settings you must provide

Put these in `.env` (never in source code; `.env` is git-ignored). `.env.example` shows all of them.

| Variable | Purpose |
|---|---|
| `SMTP_HOST` (`smtp.gmail.com`), `SMTP_PORT` (`587`), `SMTP_SECURITY` (`starttls`) | Gmail server |
| `SMTP_USER` | The sender account. Local `.env` is set to `Sangeethavk2000@gmail.com` |
| **`SMTP_PASSWORD`** | **A 16-character Gmail App Password** (needs 2-Step Verification). Not provided: you must add it |
| `SMTP_FROM_NAME` | Display name, default "Student Placement Management System" |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` (or `TWILIO_MESSAGING_SERVICE_SID`) | SMS gateway. Not provided |
| `SMS_DEFAULT_COUNTRY_CODE` | Default `+91` for 10-digit numbers |

To turn it on: add the App Password, restart, run `npm run test:email -- you@example.com`, then in
**Admin > Settings > Email and SMS notifications** send a test and tick the switch. A channel cannot be switched
on until its test succeeds. Password-reset emails need only the SMTP settings.

## 6. Test results

| Requirement | How it was tested | Result |
|---|---|---|
| 1. CSV import | 6 backend tests (good file, hashed passwords, missing columns, wrong type, empty, binary, bad rows, duplicates in file and database, limit, template, semicolon files, admin-only); real file upload in the browser with a 7-row file (2 imported, 5 failed with reasons) | Pass |
| 2. Alerts | 3 tests; browser: review, unreview, delete, keep, reload | Pass |
| 3. Approvals | Test that the response has no alert data; browser | Pass |
| 4. Reports | Test that each student's PDF holds only that student's name and register number; browser downloads | Pass |
| 5. Sign-up | 17 tests (every validation, duplicate in any letter case, hashed password, wizard, permissions, rate limit); browser | Pass |
| 6. Forgot email / password | 10 tests against a fake Gmail server (code arrives, one use, expiry, lock after 5 wrong tries, old sessions end, code not stored, no account revealed, rate limits); browser with the received code | Pass |
| 7. Accept / reject | 4 tests (request and accept, reject and send again, other company blocked, no recruiter account); browser | Pass |
| 8. Interview status | 5 tests plus admin-notification text checked in the browser | Pass |
| 9. Email and SMS | 11 tests against a fake Gmail server and a fake SMS gateway (all fields present, sender, once only, failures recorded, retry, unreachable gateway, no phone, switches, test-before-enable); browser | Pass |
| Existing features | Earlier 23 tests, the 20-step end-to-end run, original questions: 0 differences | Pass |

Total: 83 backend tests, 20 end-to-end checks (`npm test`, `npm run e2e`).

## 7. Not done or not possible here

- **No real Gmail or SMS message was sent.** No App Password or SMS account exists in this project. The code is
  tested against local stand-ins that speak the same protocols (SMTP with login; the Twilio HTTP API). STARTTLS
  and Gmail's own acceptance of the login could not be exercised.
- **Twilio and India:** messages to Indian numbers normally need a registered sender and DLT approval. Without it
  they may be blocked even when the code works. Other gateways would need a small provider added in `delivery.py`.
- **Students who register themselves enter their own marks.** They are not verified and the admin can correct them.
  The email address is not verified either, so a mistyped address cannot receive a reset code.
- **Forgot Email ID** shows only a masked address after the student matches name and registered mobile number;
  the alternative is a request to the placement office, which appears in the admin's notifications.
- **Admin "assigns" a student to a recruiter** by approving the match: the request goes to the recruiters of that
  job's company. A company with no recruiter account is connected directly, because nobody could answer.
- Rate limits are kept in memory, so they reset when the server restarts.
