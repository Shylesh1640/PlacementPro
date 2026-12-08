# PlacementPro

**AI-Powered Placement Ecosystem – Assess • Match • Connect**

A full‑stack placement platform that runs completely locally – no Supabase cloud, no external database.  
All backend logic (auth, REST, storage) is powered by a SQLite database accessed through a small Node.js server.

---

## Architecture

```
Three User Portals (Student | Admin | Industry Partner)
        │
        ▼
React + TypeScript Frontend (Vite)
        │
        ▼
Local Node.js server (SQLite)
        │
        ├── Auth (GoTrue‑compatible /auth/v1/* – JWT, signup, login, admin users)
        ├── REST (PostgREST‑compatible /rest/v1/* – tables, embeds, upserts, count/HEAD)
        └── Storage (/storage/v1/object/… – upload, public GET, delete)
        │
        ▼
SQLite database (server/placementpro.sqlite)
        │
        └─ AI Service (Python FastAPI, optional, http://localhost:8000)
                 ├── Job Matching (TF‑IDF + cosine similarity)
                 ├── Readiness & Skill‑Gap Analysis
                 └── AI‑Assisted Proctoring (OpenCV face detection)
```

---

## Monorepo Structure

```
PlacementPro/
├── web/                    # React + TypeScript frontend
│   ├── src/
│   │   ├── components/     # UI components + layout + guards
│   │   ├── contexts/       # AuthContext
│   │   ├── lib/            # supabase client (now points at local URL)
│   │   ├── pages/
│   │   │   ├── auth/       # Login, Register
│   │   │   ├── student/    # Student portal (9 pages)
│   │   │   ├── admin/      # Admin portal (12 pages)
│   │   │   └── partner/    # Industry partner portal (8 pages)
│   │   └── types/          # TypeScript types + Database type
│   └── .env.local          # VITE_SUPABASE_URL=http://localhost:54321
│
├── ai-service/             # Python FastAPI microservice (optional)
│   ├── app/
│   │   ├── api/            # Route handlers
│   │   ├── models/         # Pydantic schemas
│   │   └── services/       # Matching, readiness, proctoring
│   ├── main.py
│   ├── Dockerfile
│   └── requirements.txt
│
├── server/                 # Local SQLite backend (new)
│   ├── index.mjs           # HTTP server on :54321, routes /auth /rest /storage
│   ├── auth.mjs            # HS256 JWT, scrypt password hashing, user/profile CRUD
│   ├── rest.mjs            # PostgREST subset: whitelisted tables, embeds, upserts
│   ├── storage.mjs         # Upload → server/storage/<bucket>/<path>, public GET, DELETE
│   ├── db.mjs              # DatabaseSync open, initDatabase(), value converters
│   ├── schema.sql          # Full SQLite schema (mirrors supabase migrations)
│   └── seed/…              # Demo data scripts
│
└── package.json            # Added scripts: server, client, db:seed, db:reset
```

---

## Environment Variables

### web/.env.local  (created by the setup script)

```
VITE_SUPABASE_URL=http://localhost:54321
VITE_SUPABASE_ANON_KEY=local-anon-key
VITE_AI_SERVICE_URL=http://localhost:8000
```

*The `VITE_SUPABASE_URL` value makes the `supabase` JavaScript client point at the local backend.*  
The `ANON_KEY` is arbitrary – the server ignores it but the client requires a non‑empty string.

### ai-service/.env  (optional, for the AI microservice)

```
SUPABASE_URL=http://localhost:54321
SUPABASE_SERVICE_ROLE_KEY=local-key
```

---

## Setup Instructions

> **You only need Node.js (v20+) and, optionally, Python for the AI service.**

### 1️⃣  Install dependencies

```bash
# From the repo root
npm install          # installs both web/ and server/ deps
```

### 2️⃣  Start the local SQLite backend

```bash
npm run server       # → http://localhost:54321
```

The server will:

* create (or open) `server/placementpro.sqlite`
* run the schema & seed demo data (admin, 10 students, 5 partners, jobs, matches, etc.)
* listen on `http://localhost:54321` for `/auth/v1/`, `/rest/v1/`, `/storage/v1/`

### 3️⃣  Start the frontend

```bash
npm run client       # → http://localhost:5173
```

The Vite dev server reads `web/.env.local` and connects to the local backend.

### 4️⃣  (Optional) Seed / reset demo data

```bash
npm run db:seed      # idempotent – creates demo users if not present
npm run db:reset     # deletes server/placementpro.sqlite and re‑seeds
```

All demo accounts use the password **`PlacementPro@2026`**:

| Email                                   | Role |
|----------------------------------------|------|
| `admin@placementpro.dev`                | admin |
| `rahul.sharma@student.placementpro.dev`| student |
| `recruit@google.placementpro.dev` etc.| partner |

### 5️⃣  (Optional) Run the AI service

```bash
cd ai-service
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate
pip install -r requirements.txt
python main.py          # runs at http://localhost:8000
```

The AI service is **optional** – the frontend works without it; proctoring events etc. will fall back to demo data.

---

## Screens Implemented

| # | Screen | Portal |
|---|--------|--------|
| 1 | Unified Login – Choose Your Role | Public |
| 2 | Student Dashboard | Student |
| 3 | Online Assessment with AI Proctoring | Student |
| 4 | Placement Readiness & Skill Gap Analysis | Student |
| 5 | AI-Based Job Matching | Student |
| 6 | Admin Dashboard | Admin |
| 7 | Industry Partner – Post Jobs | Partner |
| 8 | Interview Scheduling | Admin |
| 9 | Placement Tracking | Student |

*Additional pages:* Student Profile, Notifications, Settings; Admin Students, Assessments, Question Bank, Job Postings, Proctoring Review, Company Verification, Analytics, Reports, Settings; Partner Dashboard, My Jobs, Applications, Interviews, Profile, Settings.

---

## Key Features

- **Role‑Based Auth**: Local JWT (access 1 h, refresh 30 d) with roles `student | admin | partner`; enforced by the server, not RLS.
- **AI Proctoring**: Webcam consent → face detection → live event feed → admin review (optional AI service).
- **Readiness Score**: Weighted formula (Academic 25 %, Aptitude 20 %, Programming 20 %, Communication 15 %, Internship 10 %, Projects 10 %).
- **AI Job Matching**: TF‑IDF + cosine similarity + hard eligibility rules + explainable output (optional AI service).
- **Skill Gap Analysis**: Per‑skill radar chart (Your Score vs Target) + actionable recommendations.
- **Notifications**: In‑app bell; email triggers only if the AI service is running.
- **Placement Tracking**: 5‑step stepper from Assessment → Offer.

---

## Seed Data (local)

The local seed script creates:

- 20 skills across categories (technical, soft‑skill, etc.)
- 3 assessments (Aptitude, Programming, Communication) with linked questions
- 10 sample students, 5 partner companies, 8 jobs, matches, applications, interviews, placements
- Readiness weights row (academic 25, aptitude 20, programming 20, communication 15, internship 10, projects 10)
- Demo proctoring events

All passwords are **`PlacementPro@2026`**.

---

## Available npm scripts (root package.json)

| Script | Description |
|---|---|
| `npm run server` | Starts the SQLite backend on `:54321` |
| `npm run client` | Starts Vite dev server (points at local backend) |
| `npm run db:seed` | Idempotent seed of demo users/data |
| `npm run db:reset` | Deletes `server/placementpro.sqlite` and re‑seeds |
| `npm run build` | Build the React app |
| `npm run dev` (in `web/`) | Vite hot‑module‑replacement |

---

## License

MIT – free for academic and commercial use.
