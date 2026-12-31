# G.R.I.D site

The website and admin backend of G.R.I.D, the student tech society at NUST PNEC. FastAPI renders the pages and the API; the database and photos live in Supabase; Vercel runs it.

The design is one idea: the site is a sheet of graph paper, and its dark theme is the blueprint of the same drawing. Colours, type and the 24 px square are set at the top of `public/assets/site.css`.

- `app/templates` pages, `public/assets` styles and scripts (no build step)
- `app/routes` the API and page routes, `app/tables.py` the database tables
- `supabase/migrations` the same tables as SQL

## Run it

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export ADMIN_TOKEN=$(python -m app.cli token)      # keep this value, it unlocks the admin API
uvicorn index:app --reload                         # http://127.0.0.1:8000
python -m pytest                                   # tests
python -m app.cli demo                             # optional: made-up sample content to look at
```

With no `DATABASE_URL`, data goes into a local SQLite file (`data/grid-dev.db`).

## Connect Supabase

1. Supabase > Connect > **Transaction pooler**, copy the string (port 6543) into `DATABASE_URL`.
2. Create the tables: `python -m app.cli migrate`. It applies every file in `supabase/migrations` once.
3. For photo uploads, also set `SUPABASE_URL` and `SUPABASE_SECRET_KEY`.

Every table has row level security on and no policies, so Supabase's public API key can't read student data. Only this server can.

## Load your real content

Copy `seed.example.json`, fill it in, then:

```bash
python -m app.cli seed my-seed.json            # add
python -m app.cli seed my-seed.json --replace  # wipe members + log first
```

Photos: `curl -X PUT -H "Authorization: Bearer $ADMIN_TOKEN" --data-binary @sara.jpg http://127.0.0.1:8000/api/admin/members/1/photo` (JPEG/PNG/WebP, max 2 MB, square works best).

## Endpoints

Public

| | |
|---|---|
| `GET /api/site` | applications open/closed, join-section label, handle, contact email, department list |
| `GET /api/members?team=rnd\|software\|comms` | members, ordered by `sort` then id |
| `GET /api/log` | milestones, newest first |
| `POST /api/applications` | the join form (`ApplicationIn` in `app/schemas.py`). Returns a reference code. 409 already applied, 403 closed, 422 invalid, 429 too many |
| `POST /api/applications/status`, `.../withdraw` | `{reference, email}`: check on an application, or delete it |
| `GET /api/events` | published events with places left and whether they are upcoming, live or past |
| `POST /api/events/{slug}/register` | returns a ticket code; `/ticket/{code}` is the ticket. Full events put people on a waitlist that moves up on its own |
| `POST /api/tickets/{code}/cancel` | gives the place to the next person waiting |
| `GET /api/projects`, `/api/announcements`, `/api/faqs` | published content |
| `POST /api/contact` | the contact form, delivered to the admin inbox |
| `GET /calendar.ics` | all events, for calendar apps to subscribe to |

Admin. Leads sign in with an account; scripts can send `Authorization: Bearer <ADMIN_TOKEN>`, which acts as president.

| Role | Can do |
|---|---|
| Editor | events, projects, announcements, FAQ, members and the log |
| Lead | everything an editor can, plus applications, registrations, door check-in and the inbox |
| President | everything, plus settings, accounts, the activity record and deleting applications |

The first account is made with `POST /api/auth/setup` (`{token, name, email, password}`, where `token` is `ADMIN_TOKEN`). It also creates the tables on an empty Supabase database. Calling it again with an existing admin's email resets that password, so keep `ADMIN_TOKEN` private.

| | |
|---|---|
| `GET /api/admin/applications[?status=]`, `GET .../applications.csv` | review / export (CSV is formula-injection safe) |
| `PATCH /api/admin/applications/{id}` | `{status: new\|interview\|accepted\|waitlist\|rejected, notes}` |
| `DELETE /api/admin/applications/{id}` | remove an applicant's data |
| `GET/POST /api/admin/members`, `PATCH/DELETE .../members/{id}`, `PUT .../members/{id}/photo` | manage members |
| `POST /api/admin/log`, `PATCH/DELETE .../log/{id}` | manage milestones (`kind`: Hackathon, Project, Research, Event) |
| `GET/POST /api/admin/events`, `PATCH/DELETE .../events/{id}`, `PUT .../events/{id}/photo` | manage events |
| `GET /api/admin/events/{id}/registrations[.csv]`, `PATCH /api/admin/registrations/{id}` | who is coming |
| `POST /api/admin/events/{id}/match` | `{team_name, registrations: [id, ...]}`: form a team from people who asked for one |
| `POST /api/admin/checkin` | `{code}`: a ticket code or the link inside its QR code |
| `GET/POST /api/admin/projects`, `announcements`, `faqs`, and `PATCH/DELETE .../{id}` | manage content |
| `GET /api/admin/messages`, `PATCH/DELETE .../{id}` | the inbox |
| `GET/PATCH /api/admin/settings` | `applications_open`, `applications_label`, `handle`, `contact_email`, `departments` |

Example: close applications and set the join-section text

```bash
curl -X PATCH http://127.0.0.1:8000/api/admin/settings \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"applications_label": "Applications close 30 Nov"}'
```

## Deploying to Vercel

1. Import the repo on Vercel. It finds the app in `index.py`; there is nothing to configure.
2. Add `ADMIN_TOKEN`, `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_SECRET_KEY` under Environment Variables.
3. Run `python -m app.cli migrate` once from your machine with the same `DATABASE_URL`.

`vercel.json` runs the server in Mumbai (`bom1`). Create the Supabase project in the same region so queries stay fast.
Rate limits are stored in the database, so they hold across all Vercel instances.
