# Tender AI

AI-powered tender analyzer: upload a tender PDF and get an eligibility
score, difficulty score, and recommendations matched against your saved
company profile. Built with Flask, Supabase (auth + database), pdfplumber,
and Groq.

## Local setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # then fill in your keys
python main.py         # http://localhost:8080
```

> The committed `.env.example` lists every variable the app reads. For
> local development `SECRET_KEY` may be left blank (the app falls back to a
> random per-process key with a warning); set a real one in production.

## Environment variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `SUPABASE_URL` | yes | Supabase project URL |
| `SUPABASE_KEY` | yes | Supabase anon/public key (auth) |
| `SUPABASE_SERVICE_KEY` | yes | Service-role key — **server only, bypasses RLS; never expose/commit** |
| `GROQ_API_KEY` | yes | Groq API key for analysis |
| `SECRET_KEY` | production | Flask session signing key; generate with `python3 -c "import secrets; print(secrets.token_hex(32))"` |
| `SESSION_COOKIE_SECURE` | optional | Set `1` once deployed over HTTPS |
| `PORT` | optional | Listen port (platforms assign it; defaults to `8080`) |

## Database schema (Supabase)

Approximate schema matching what `auth.py` reads/writes — **verify against
your existing live tables before applying anything; do not run this blindly
against a production project.**

```sql
create table if not exists public.company_profiles (
  user_id uuid primary key,
  company_name text,
  registration_number text,
  pan_number text,
  turnover double precision,
  experience integer,
  domain text,
  sub_domains text,
  employee_count integer,
  certifications text,
  address text,
  phone text,
  company_email text
);

create table if not exists public.tender_history (
  id bigint generated always as identity primary key,
  user_id uuid not null,
  project_name text,
  project_value text,
  location text,
  deadline text,
  required_turnover text,
  required_experience text,
  eligibility_score integer,
  difficulty_score integer,
  summary text,
  recommendations jsonb,
  created_at timestamptz not null default now()
);

create index if not exists tender_history_user_created_idx
  on public.tender_history (user_id, created_at desc);
```

All table access in `auth.py` goes through the service-role client with an
explicit `user_id` filter, so correctness of that filter is the data-isolation
boundary. Keep the service key server-side only.

## Deployment

The `Procfile` runs gunicorn bound to `$PORT` (default 8080) with a 120s
worker timeout (the Groq analysis call is synchronous and can exceed
gunicorn's 30s default).

Before deploying a release that includes the session-secret change, set
`SECRET_KEY` in the host's environment variables. Existing sessions will be
invalidated once (users log in again) — that is expected when rotating a
signing key.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Tests mock Supabase/Groq and need no real keys.
