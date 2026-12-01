# GTA Real Estate Leads API

![Python](https://img.shields.io/badge/Python-3.12+-3670A0?style=flat&logo=python&logoColor=ffdd54)
![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=flat&logo=fastapi&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?style=flat&logo=supabase&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?style=flat&logo=vercel&logoColor=white)
[![Live API](https://img.shields.io/badge/Live%20API-leads--api-2ea44f?style=flat)](https://leads-api-one.vercel.app/docs)

A REST API built with **Python + FastAPI**, **Supabase (PostgreSQL)**, and **Vercel** for capturing, deduplicating, and managing real estate leads across website forms, social ads, phone calls, and referrals.

🔗 **Live Swagger Docs:** [leads-api-one.vercel.app/docs](https://leads-api-one.vercel.app/docs)

---

## 1. Local Setup & Running Tests

### Prerequisites
- Python 3.12+
- A free [Supabase](https://supabase.com) project

### Setup
1. **Create the database schema:** Run [`supabase/migrations/001_create_leads.sql`](supabase/migrations/001_create_leads.sql) in the Supabase SQL Editor.
2. **Create a virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```
3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Fill in `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `API_KEYS` (a comma-separated list of secret keys).
4. **Run locally:**
   ```bash
   uvicorn app.main:app --reload
   ```
   Interactive API docs are available at `http://127.0.0.1:8000/docs`.

### Running Automated Tests
Tests use FastAPI's `TestClient` with an in-memory repository so they run without external network calls:
```bash
pytest -v
```

---

## 2. API Endpoints & Examples

All `/api/leads*` endpoints require the `x-api-key` header.

### `POST /api/leads` — Create (or merge) a lead
**Request:**
```bash
curl -X POST https://<your-app>.vercel.app/api/leads \
  -H "Content-Type: application/json" \
  -H "x-api-key: <YOUR_API_KEY>" \
  -d '{
    "name": "Sarah Jenkins",
    "phone": "(416) 555-0199",
    "email": "Sarah.Jenkins@example.com",
    "source": "website",
    "budget": 950000,
    "looking_for": "3-bed detached in Brampton",
    "notes": "Prefers evening calls"
  }'
```
**Response (`201 Created`):**
```json
{
  "lead": {
    "id": "b3f1c7a0-6e2d-4d4a-9e1a-1234567890ab",
    "name": "Sarah Jenkins",
    "phone": "+14165550199",
    "email": "sarah.jenkins@example.com",
    "source": "website",
    "budget": 950000.0,
    "looking_for": "3-bed detached in Brampton",
    "status": "new",
    "notes": [
      { "text": "Prefers evening calls", "created_at": "2026-11-30T15:30:00Z", "kind": "agent" }
    ],
    "created_at": "2026-11-30T15:30:00Z",
    "updated_at": "2026-11-30T15:30:00Z"
  },
  "duplicate": false
}
```

### `GET /api/leads` — List leads (filtered + paginated)
**Request:**
```bash
curl "https://<your-app>.vercel.app/api/leads?status=new&source=website&limit=20&offset=0" \
  -H "x-api-key: <YOUR_API_KEY>"
```
**Response (`200 OK`):**
```json
{
  "items": [ ... ],
  "total": 1,
  "limit": 20,
  "offset": 0,
  "has_more": false
}
```

### `GET /api/leads/:id` — Get a single lead
**Request:**
```bash
curl https://<your-app>.vercel.app/api/leads/b3f1c7a0-6e2d-4d4a-9e1a-1234567890ab \
  -H "x-api-key: <YOUR_API_KEY>"
```

### `PATCH /api/leads/:id` — Update status and/or append a note
**Request:**
```bash
curl -X PATCH https://<your-app>.vercel.app/api/leads/b3f1c7a0-6e2d-4d4a-9e1a-1234567890ab \
  -H "Content-Type: application/json" \
  -H "x-api-key: <YOUR_API_KEY>" \
  -d '{
    "status": "contacted",
    "note": "Spoke for 10 mins; booking viewing for Saturday."
  }'
```

---

## 3. Assumptions & Design Decisions

* **Duplicate Leads (Phone Normalization + Merge):**
  Canadian phone numbers arrive in many formats (`(416) 555-0199`, `1-416-555-0199`, `416.555.0199`). Every incoming phone number is validated against NANP rules and normalized to E.164 (`+1XXXXXXXXXX`), with a `UNIQUE` constraint in Postgres. If a duplicate phone number is submitted, the API **merges** into the existing lead (`200 OK`, `"duplicate": true`), appends a timestamped system note recording the new `source`, and fills any previously empty optional fields (`email`, `budget`, `looking_for`). This prevents double follow-ups without losing new context.
* **Status Transitions:**
  Leads always start as `new` (client-supplied `status` on `POST` is ignored). Allowed transitions:
  * `new` → `contacted`, `qualified`, `closed_lost`
  * `contacted` → `qualified`, `closed_won`, `closed_lost`
  * `qualified` → `closed_won`, `closed_lost`
  * `closed_won` → terminal (no further status changes)
  * `closed_lost` → `contacted` (allows reopening if a lead re-engages)
  Invalid transitions (e.g., `new` → `closed_won` or modifying `closed_won`) return `400 BAD_REQUEST`.
* **Error Format & Auth:**
  Every error returns a consistent envelope: `{"error": {"code": "...", "message": "...", "details": ...}}`. Missing `x-api-key` returns `401`, invalid key returns `403` (checked with `hmac.compare_digest`), invalid input returns `400`, and missing leads return `404`.
* **Pagination at Scale:**
  `GET /api/leads` defaults to `limit=20` and enforces `1 <= limit <= 100`, ordered by `(created_at DESC, id DESC)` with composite Postgres indexes on `(status, created_at DESC, id DESC)` and `(source, created_at DESC, id DESC)` so queries stay fast across thousands of rows.

---

## 4. What I Skipped / Would Do Next
* **Keyset (cursor) pagination:** Offset pagination works well for thousands of leads, but keyset cursor pagination (`?cursor=...`) would avoid `OFFSET` scan overhead at 100k+ rows.
* **Per-key / per-source API keys & rate limiting:** Storing hashed API keys in a database table with per-key rate limiting (e.g., Upstash Redis) and audit logs of which agent updated a lead.
* **Integration test against live Supabase:** Current automated tests use an in-memory repository; adding an optional CI test against a staging Supabase instance would verify SQL triggers and constraints end-to-end.

---

## 5. AI Tooling Note
I used AI coding assistance to scaffold the FastAPI boilerplate, Pydantic validators, and initial `pytest` cases. One thing I had to catch and fix was phone validation: the initial AI-generated regex only checked for 10 digits (`^\d{10}$`), which would accept invalid numbers like `000-000-0000` or `123-456-7890` and fail on `+1` country-code prefixes. I replaced it with NANP area/exchange code validation (`[2-9]XX[2-9]XXXXXX`) and explicit `+1` normalization matching the Postgres `CHECK` constraint.
