# G.R.I.D site

The website and admin dashboard of G.R.I.D, the student tech society at NUST PNEC.

FastAPI renders the pages and the API. Supabase holds the database and photos. Vercel runs it. There is no build step.

## What it does

**For students**

- A front page where the logo is made of cells and runs Conway's Game of Life
- A join form with a reference code, a status page, and a way to delete your own application
- Events with countdowns, places, a waitlist that moves up on its own, and calendar files
- Hackathons with tracks, prizes, rules, winners, team registration and team matching
- A ticket with a QR code for every registration
- Projects, announcements, members, a log of finished work, FAQ and a contact form
- Two themes: graph paper and its blueprint. Press `Ctrl K` anywhere for the quick menu

**For the society's leads, at `/admin`**

| Role | Can do |
|---|---|
| Editor | events, projects, announcements, FAQ, members and the log |
| Lead | everything an editor can, plus applications, registrations, door check-in and the inbox |
| President | everything, plus settings, admin accounts, the activity record and deleting applications |

## Put it online

You need a free Supabase project and a free Vercel account. Use the Mumbai region for both, because it's the closest to Karachi.

1. **Supabase.** Create a project in *South Asia (Mumbai)*. Click **Connect** and copy the **Transaction pooler** string (port 6543), with your database password filled in.
2. **Vercel.** Import this repository. Before you deploy, add these under Environment Variables:

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | the Supabase string from step 1 |
   | `ADMIN_TOKEN` | 32 or more random characters. `python -m app.cli token` makes one |
   | `SUPABASE_URL` | Supabase > Settings > API, the project URL |
   | `SUPABASE_SECRET_KEY` | Supabase > Settings > API keys, a secret key |
   | `SITE_URL` | your final address, like `https://grid.example.com` (optional) |

3. **Set up.** Open `https://your-site/admin`, enter the `ADMIN_TOKEN`, and pick the president's name, email and password. This creates the tables and the photo bucket too.
4. Fill in **Settings** and **Members**, then add your first event.

Keep `ADMIN_TOKEN` and `SUPABASE_SECRET_KEY` private. Anyone with the first one can reset any admin's password.

**After an update that adds a file to `supabase/migrations`,** run `python -m app.cli migrate` with the same `DATABASE_URL`. It only applies what's new.

## Run it on your computer

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export ADMIN_TOKEN=$(python -m app.cli token)      # PowerShell: $env:ADMIN_TOKEN = python -m app.cli token
echo $ADMIN_TOKEN                                  # you need it once, at /admin
python -m app.cli demo                             # optional: made-up sample content
uvicorn index:app --reload                         # http://127.0.0.1:8000
```

With no `DATABASE_URL`, everything goes into a local SQLite file, `data/grid-dev.db`. Delete the file to start over.

`python -m app.cli seed my-seed.json` loads real settings, members and log entries in one go. Copy `seed.example.json` to start.

## Tests

```bash
python -m pytest
TEST_DATABASE_URL=postgresql://localhost/an_empty_database python -m pytest   # same tests on Postgres
```

The second line wipes that database's `public` schema before every test, so never point it at a real one. GitHub runs both on every push.

## How it's protected

- **Student data is closed by default.** Every table has row level security on and no policies, so Supabase's public API key reads nothing. Only this server can.
- **Rate limits live in the database**, so they hold across all Vercel instances. They're counted per network and per email. The network limits are generous, because a whole campus can share one address.
- **Admin accounts** use scrypt password hashes and server-side sessions in `HttpOnly`, `SameSite=Strict` cookies. Sessions end when a password, role or account changes. Changes need a CSRF token and are refused from other websites.
- **Sign-in locks** for 15 minutes after repeated wrong passwords.
- **Pages** have a strict content security policy with no inline scripts and no third-party scripts, fonts or trackers. Text from admins is Markdown with HTML switched off.
- **Uploads** are checked by their contents, capped at 2 MB, and resized in the browser first, which removes location data.
- **CSV exports** can't carry spreadsheet formulas. IP addresses are only stored as keyed hashes.
- **Every admin change** is recorded with who made it, in the same transaction as the change.

## Where things are

| Path | What's there |
|---|---|
| `index.py` | what Vercel loads |
| `app/routes/` | pages and API, one file per area |
| `app/events.py` | seats, waitlists, teams and calendar files |
| `app/auth.py`, `app/limits.py`, `app/middleware.py` | accounts, rate limits, request checks |
| `app/tables.py`, `supabase/migrations/` | the tables, in code and as SQL. Change both together; a test compares them |
| `app/templates/`, `public/assets/` | pages, styles and scripts |
| `public/assets/site.css` | colours, type and spacing, at the top |

Set `GRID_DOCS=1` to list the whole API at `/openapi.json`.
