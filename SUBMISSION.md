# Full-Stack Assessment Submission

## Candidate information
- **Name:** Ashar
- **Email:** asharriaz469@gmail.com
- **GitHub username:** Ashar-riaz
- **Time spent:** 3-4 hours (Part 1) | 2–3 hours (Part 2)

---

## What I delivered
A full-stack lead dashboard:
- Next.js (App Router) + TypeScript + Tailwind + shadcn/ui frontend with Login, Signup, Dashboard UI
- FastAPI backend with SQLite persistence, REST endpoints, JWT auth, and WebSocket real-time updates

---

## How to run locally

### Backend
```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
### Frontend
```bash
cd frontend
npm install
npm run dev
```

Frontend: http://localhost:3000
Backend: http://127.0.0.1:8000
API docs: http://127.0.0.1:8000/docs


# Part 1: Technical decisions

## Data approach (Option A or B, and why)
**Option B (API approach):** The dashboard loads leads from the FastAPI backend using REST endpoints with pagination and filtering.

## Key UI decisions
- Used shadcn/ui components for clean, consistent UI (Card, Table, Dialog, Select, Button, Input).
- Responsive layout for desktop/mobile.
- Empty state message shown when no leads match filters.

## How filtering works
- Search field filters by name/email via `GET /leads?q=...`
- Status dropdown filters via `GET /leads?status=...`
- Pagination is handled using `page` and `page_size`.

## shadcn/ui components used
- Card
- Table
- Dialog
- Select
- Button
- Input
- Textarea
- Badge


# Part 2: Technical decisions

## API endpoints implemented
- `POST /auth/signup`
- `POST /auth/login`
- `GET /leads`
- `GET /leads/{id}`
- `POST /leads`
- `PATCH /leads/{id}`
- `DELETE /leads/{id}`

## Storage choice and why
SQLite for simplicity and quick setup. Data is persisted in `app.db`.

## WebSocket approach
- WebSocket endpoint: `WS /ws/leads`
- Broadcasts events:
  - `lead_created`
  - `lead_updated`
  - `lead_deleted`
- Frontend listens and updates UI in real-time.

## How I avoided duplicate updates
Updates are merged by lead `id` (replace existing lead on update event).

## What I would do next for production
Use Postgres, environment-based secrets, refresh tokens, RBAC, audit logs, structured logging, and rate limiting.


# Reflection

## If I had more time, I would
- Add create-lead UI flow with validation
- Add server-side auth guard/middleware for protected routes
- Add total count for better pagination UX

## One thing I kept intentionally simple (and why)
Stored JWT token in localStorage for simplicity (assessment scope).

## Biggest risk or known bug
- WebSocket connection assumes backend is reachable; UI could show a reconnect state if backend restarts.
- SQLite is fine for local testing but not for production scaling.


# AI usage

**Did you use AI tools?** Yes

**If yes, which ones and for what?**  
Used ChatGPT for generating boilerplate FastAPI + Next.js code structure and shadcn/ui component setup.
