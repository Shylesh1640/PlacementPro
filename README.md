# PlacementPro: Student Placement Readiness Prediction System

Sri Balaji Polytechnic College. Student profiling, proctored assessments, ML readiness prediction,
skill-gap training, AI job matching, placement approval, interview tracking and reports.

React + Vite frontend, Flask backend, SQLite database, local model files. No cloud services.

## Prerequisites

| Tool | Version |
|---|---|
| Python | 3.10 or newer |
| Node.js | 20.19+ or 22.12+ |
| Internet | only for the first setup, and to play the training videos |

Hardware: the project report's minimum (Intel i3, 4 GB RAM) is the design target. It has not been
measured on such a machine.

## Run

```bash
npm run dev
```

The first run sets everything up (virtualenv, packages, database, seed data, model download and
training), then starts both servers. Open <http://localhost:5173>. `npm run setup` does the setup alone.

## Administrator account

| Email | Password |
|---|---|
| `admin@placement.local` | `Admin@12345` |

These are defaults from `.env.example`. **Change `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `.env` before
the first run** (or use Change password). They are only read when the database is first created.

## Accounts

- **Students** can create their own account (**Create account** on the login page: name, age, email, password), or
  the admin creates them (Students, or CSV import). Admin-created students change the temporary password first.
  Everyone then completes a mandatory profile wizard. Forgotten passwords are reset with a code sent by email;
  **Forgot email ID** shows a masked hint after the student confirms their name and registered mobile number.
- **Recruiters** register at `/register` and can do nothing until approved under Recruiters.

## Folder structure

```
backend/     Flask app: routes/, services/, scoring/, seed/, tests/, schema.sql, data/ (database, uploads)
frontend/    React + TypeScript (Vite). public/models/ holds the face detector
ml/          Readiness model code, DATA_SOURCES.md, artifacts/ (metrics and charts)
models/      Downloaded models and MANIFEST.md
scripts/     setup, dev, model download, end-to-end run
docs/        FLOW_COVERAGE.md
```

## Scoring

- **Profile Score**: weighted formula, documented in `backend/scoring/profile_score.py`
  (academics 35, skills 20, projects 15, internships 15, certifications 10, resume and links 5).
- **Readiness**: `0.7 x rule score + 0.3 x model probability`; the rule score weighs profile 25,
  aptitude 25, programming 30, communication 20 (`backend/scoring/readiness.py`).
  80 and above Ready, 60 to 79 Needs Improvement, below 60 At Risk.
- **Job match**: average of text similarity and exact required-skill overlap (`backend/services/matching.py`).

All weights and thresholds can be changed under Settings.

## Models

| | Model | Pretrained? | Source |
|---|---|---|---|
| M1 readiness | Logistic regression | **No, trained here** | Campus Recruitment CSV, see `ml/DATA_SOURCES.md` |
| M2 face detection | MediaPipe BlazeFace (short range) | Yes | Google MediaPipe models |
| M3 job matching | all-MiniLM-L6-v2 (8-bit ONNX) | Yes | Hugging Face `sentence-transformers` |

`models/MANIFEST.md` lists each file with source, licence and size. M4 is not used.

## Retraining the readiness model

In the app: **Readiness model > Retrain with validated data**. It uses the public data plus recorded
interview outcomes (Selected / Rejected), optionally plus a CSV with columns
`ssc_p,hsc_p,degree_p,etest_p,workex,status`.

To go back to the public-data-only model:

```bash
node scripts/py.mjs scripts/download_models.py --retrain
```

## Email and SMS

Interview details are sent to the student by email and SMS. Add the Gmail **App Password** and, for SMS, the
Twilio details to `.env` (see `.env.example`), then check with `npm run test:email -- you@example.com` and switch
each channel on under **Admin > Settings > Email and SMS notifications** (a successful test comes first).
The same page shows a log of every message with its status and any error, and can retry a failed one.
Details: [docs/ENHANCEMENTS.md](docs/ENHANCEMENTS.md).

## Checks

```bash
npm test                    # backend tests
npm run e2e                 # whole flow over HTTP, on a temporary database
npm run test:email -- you@example.com   # one real test email with the settings in .env
npm run verify:questions    # original questions unchanged
npm run validate:resources  # every training video still exists (needs internet)
```

## Data and safety notes

- To start again with an empty database, stop the app and delete `backend/data/`.
- Proctoring runs in the browser; no video is stored or uploaded. Alerts are indicators for review, not
  proof of malpractice. Browser-side checks can be bypassed by a determined student.
- This runs Flask's development server bound to `127.0.0.1`. Before exposing it to a network, put it
  behind a production server with HTTPS. Camera access also needs HTTPS on any host other than localhost.
- Email (Gmail SMTP) and SMS (Twilio) are optional and set only in `.env`. In-app notifications always work.
