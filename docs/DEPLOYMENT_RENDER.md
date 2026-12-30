# Fallback: deploying the controlled beta on Render (paid)

> The free setup in [DEPLOYMENT.md](DEPLOYMENT.md) is the current plan. This one still works, but costs money.
> NDMA warnings and PWD closures are switched off, so the refresh job only reads weather. Use your
> current branch name where this page says `beta-deployment`.

The frontend goes on **Vercel**; the API, database and scheduled refresh go on **Render**.
Nothing here has been deployed yet. Platform details and prices were checked on 30 December 2026.

This is a **controlled beta for invited testers**. It is not production-ready and it is **not an
emergency service**: it contacts nobody, and its risk scores have not been validated.

```
Tester's browser ──► Vercel (static React build)
        │
        └─ X-Beta-Code ──► Render web service: uvicorn backend.main:app
                                    │
                            Render Postgres 18 ◄── Render cron job, every 2 hours
```

| Part | Render plan | Estimated cost per month |
|---|---|---:|
| API | `0.5c-512mb` | $7.00 |
| Postgres | `0.1c-256mb` + 1 GB | $6.30 |
| Refresh job | `0.5c-512mb` | $1.00 (minimum) |
| **Total** | | **about $14.30** |

These are estimates from Render's published prices, not a quote. Tax, extra bandwidth, more storage or a
paid workspace add to them. Check the amounts Render shows before you click Apply.

**Why Postgres:** Render erases local files on every deploy, and its scheduled jobs cannot reach a
service's disk, so the SQLite file cannot be shared between the API and the refresh job.
**Why not the free plans:** a free database expires after 30 days, and a free API sleeps and cannot
run the migration step. Your computer keeps using `backend\pahadlink.db`; nothing about local use changes.

## Before you start

- [ ] **Permission.** No reuse licence was found for the NDMA warnings or PWD closures. Ask both before
      going beyond a small invited group. See [data_sources.md](data_sources.md).
- [ ] **Non-commercial use.** The free Open-Meteo service and Vercel's Hobby plan are for
      non-commercial use only.
- [ ] **The GitHub repository is public.** Anything committed is visible to everyone. Consider making it private.
- [ ] Choose an access code: 12 or more characters, not used anywhere else. Keep it in a password manager.
- [ ] **Node 24** on your computer (`node -v`). Node 20 no longer gets security updates and the lint tools
      now ask for 22.18 or newer. On Vercel, `frontend/package.json` selects Node 24; its own default is 26.
- [ ] Decide what to tell testers: their help requests, including location, are stored.

## 1. Check and commit

From the project folder, in PowerShell:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m pytest -q
cd frontend; npm ci; npm run lint; npm run build; cd ..

git branch --show-current      # must say beta-deployment
git status                     # no .db, .env, .log, data\field or backup files should be listed
git add -A
git diff --cached --stat       # read this list before committing
git commit -m "Prepare hosted beta"
git push -u origin beta-deployment
```

If the first command says something else, run `git switch beta-deployment`. The branch already exists, so
`git switch -c` would fail.

## 2. Render: API, database and refresh job

1. Render Dashboard → **New → Blueprint** → connect the repository → choose the `beta-deployment`
   branch. Render reads `render.yaml`.
2. Fill in the two values it asks for:
   - `PAHADLINK_BETA_CODE`: your access code.
   - `PAHADLINK_CORS_ORIGINS`: the Vercel address. If you don't know it yet, enter
     `https://example.invalid` and correct it in step 5.
3. **Apply**, and wait until the API is *Live*. The migration creates the empty tables first.
4. Note the API address, for example `https://pahadlink-beta-api.onrender.com`, and check it:

```powershell
$api = "https://pahadlink-beta-api.onrender.com"      # your address
Invoke-RestMethod "$api/health"                       # status: ok
```

**The refresh job will show as failed until step 3 is done, and Render may email you about it.** That is
expected: with no roads to fetch weather for, it prints "No corridors imported yet", writes nothing and
exits with an error rather than reporting a success that didn't happen.

## 3. Copy your local data into Postgres

Copying is better than importing again on Render: it is quicker, and it brings your field data, which is not in git.

1. Refresh the local data: `.\venv\Scripts\python.exe -m scripts.ingest refresh`
2. Find your IP address (search the web for "what is my IP"). Render → `pahadlink-beta-db` → **Info → Networking**:
   add that one address, ending in `/32`. Never add `0.0.0.0/0`: that opens the database to everyone.
3. Copy the **External Database URL**. It contains the password, so don't paste it into a command, a file or a chat.
4. Run this, pasting the URL when asked. It shows as dots and isn't kept in the command history:

```powershell
$secret = Read-Host "External Database URL" -AsSecureString
$env:DATABASE_URL = [System.Net.NetworkCredential]::new("", $secret).Password
.\venv\Scripts\python.exe -m scripts.copy_to_hosted --dry-run
```

5. Read the output: what would be copied, and what would be skipped and why. If it looks right:

```powershell
.\venv\Scripts\python.exe -m scripts.copy_to_hosted
Remove-Item Env:DATABASE_URL; Remove-Variable secret
```

6. **Remove your IP address from the access list again**, and check the list is empty.

What the copy does:

- Opens SQLite **read-only**. The local file is not changed.
- Copies pilot data only. Demo data, help requests, emergency events, messages and reports typed into the
  app on your computer all stay there.
- Leaves out NDMA warnings and PWD closures until reuse is permitted.
- Skips any row that depends on something not copied, and prints how many and why.
- Leaves out failed imports, and the file names and error text of field-data imports.
- Works in two separate transactions. First it brings the tables up to date (normally already done by the
  deploy). Then it copies all the rows and compares the counts. If the copy fails, every copied row is
  rolled back, but the tables from the first step can remain. Fix the cause and run it again.
- Refuses to run if **any** PahadLink table in the hosted database has a row, even one help request, or if
  there is no pilot data to copy. So don't use the app until this step is done. After this step the **hosted database is
  the master copy**; the two do not sync.

**Always remove `DATABASE_URL` afterwards.** While it is set, every command in that window uses the
hosted database. Commands print `Database: Postgres ...` when that is the case, and the demo-data
generators and the test suite refuse to run.

## 4. Start the refresh job

Render → `pahadlink-beta-refresh` → **Trigger Run**. The log should show `success` for weather
and `OFF` for warnings and closures. It then runs every 2 hours.

If a source fails, its existing data is kept, the run is marked failed, and the app labels the data
stale once it is too old (warnings 3 hours, weather 6, closures 24).

> **Not yet proven:** whether the NDMA and PWD sites accept requests from Render's Singapore servers,
> and whether Open-Meteo's free limit is affected by other customers sharing Render's addresses.
> This first run answers both.

**If a source is blocked from Render**, refresh from your computer instead. Allow your IP as in step 3, then:

```powershell
$secret = Read-Host "External Database URL" -AsSecureString
$env:DATABASE_URL = [System.Net.NetworkCredential]::new("", $secret).Password
.\venv\Scripts\python.exe -m scripts.ingest refresh
Remove-Item Env:DATABASE_URL; Remove-Variable secret
```

Remove your IP address from the access list afterwards.

## 5. Vercel: frontend

1. Vercel → **Add New → Project** → import the repository.
2. **Root Directory: `frontend`**. The build commands, output folder and security headers come from
   `frontend/vercel.json`.
3. Environment variable, Production: `VITE_API_BASE` = the API address from step 2, with `https://`
   and no path. **Never put the access code or any secret in a `VITE_` variable**: they are public.
4. Deploy. This first deployment uses the older `main` branch, so ignore the result, even if it fails.
5. **Project Settings → Environments → Production → Branch Tracking**: `beta-deployment`, Save. Then
   push any commit to that branch, or promote its latest deployment, to put the beta in production.
6. Copy the production address. In Render → `pahadlink-beta-api` → **Environment**, set
   `PAHADLINK_CORS_ORIGINS` to exactly that, for example `https://pahadlink.vercel.app`, then deploy the API again.

`VITE_API_BASE` is built into the files, so redeploy the frontend after changing it. Vercel preview
addresses are not in the allowed list, so previews show no data unless you add them.

## 6. Check before inviting anyone

```powershell
$api = "https://pahadlink-beta-api.onrender.com"; $web = "https://pahadlink.vercel.app"
$head = @{ "X-Beta-Code" = (Read-Host "Access code") }

try { Invoke-RestMethod "$api/api/routes" } catch { $_.Exception.Response.StatusCode.value__ }   # 401
(Invoke-RestMethod "$api/api/routes" -Headers $head).routes.Count                                # 12
(Invoke-RestMethod "$api/api/data/status" -Headers $head).mode                                   # pilot
(Invoke-RestMethod "$api/api/health/database" -Headers $head).engine                             # postgresql
(Invoke-WebRequest "$api/api/routes" -Headers ($head + @{ Origin = $web }) -UseBasicParsing).Headers["Access-Control-Allow-Origin"]
```

On a phone:

- [ ] A wrong code is refused and the right one works. 112 and 108 show on the code screen.
- [ ] Each corridor shows a road, a weather age and "Not known: landslides".
- [ ] Transport says no timetable has been collected. There is no "DEMO DATA" banner.
- [ ] SOS says **nobody has been contacted** and shows 112 and 108. Do not actually call them.
- [ ] In aeroplane mode, SOS still shows 112 and 108 if the page is already open. The app does **not** open without a connection.

## Running the beta

| Task | How |
|---|---|
| Update | Push to `beta-deployment`; Vercel deploys by itself. On Render, **Manual Deploy** both the API and the refresh job |
| Change the access code | Change `PAHADLINK_BETA_CODE` on Render and redeploy. Every tester must enter the new one |
| Close the beta at once | Suspend `pahadlink-beta-api`, or change the code |
| Add field data | Keep the CSV in `data\field\`, set `DATABASE_URL` as in step 3, then `scripts.ingest csv ...` with `--dry-run` first. Remove the variable and your IP afterwards |
| Roll back | Render → Deploys → **Rollback**; Vercel → Deployments → **Promote**. Migrations only add tables and columns, so older code still runs |
| Restore data | Render → database → **Recovery**: any moment in the past 3 days (7 on higher workspaces). Take an export before risky work |
| Watch freshness | The refresh job's run history, or *Map → Sources* in the app |

**Delete testers' personal data** when the beta ends, or on request. Use `psql`, pgAdmin or
another Postgres client with the external URL, and allow your IP only while you do it:

```sql
DELETE FROM help_requests;            -- locations and descriptions
DELETE FROM emergency_events;         -- simulated crash tests
DELETE FROM community_reports WHERE source = 'app_user';
```

## Settings

| Variable | Where | Meaning |
|---|---|---|
| `DATABASE_URL` | Render, both services | Set by the Blueprint. The app refuses to start on Render without it |
| `PAHADLINK_BETA_CODE` | Render API | Required when hosted, 12+ characters |
| `PAHADLINK_CORS_ORIGINS` | Render API | Allowed frontend addresses, comma-separated: exact `https://` origins, no path. The API won't start with a `*` anywhere in them |
| `PAHADLINK_DATA_MODE` | Render, both services | Must stay `pilot`. The API won't start with anything else |
| `VITE_API_BASE` | Vercel | Backend address. Public |
| `RENDER` | Set by Render | Turns on the hosted rules |

When hosted, every `/api/` call needs the access code, API documentation pages are off, and the
simulated connectivity, message and emergency-list endpoints are disabled because their state is
shared by all users. The Streamlit dashboard is a local tool and is not deployed.

## Limits of this beta

- One shared code controls access. There are no user accounts, and no limit on how often a tester can call the API.
- SOS is experimental, and crash detection is off when hosted. PahadLink contacts nobody and has no way to.
- Every journey query stores a small risk record. Watch the database size on its page in Render.
- No corridor is fully covered. See [coverage_report.md](coverage_report.md).

## Trying the Postgres setup locally (optional)

The tests can also run on a local Postgres database. They empty it, so its name must end in `_test`:

```powershell
$env:PAHADLINK_TEST_POSTGRES = "postgresql://postgres:yourpassword@localhost:5432/pahadlink_test"
.\venv\Scripts\python.exe -m pytest -q
Remove-Item Env:PAHADLINK_TEST_POSTGRES
```

## If documents look garbled in PowerShell

The files are valid UTF-8. Windows PowerShell 5.1 assumes another encoding and shows `—` as `â€”`. Use
`Get-Content docs\DEPLOYMENT.md -Encoding UTF8`. Don't save a file from a view that looks garbled.

Sources: [Blueprint reference](https://render.com/docs/blueprint-spec) ·
[Render free plan limits](https://render.com/docs/free) · [Cron jobs](https://render.com/docs/cronjobs) ·
[Postgres connections](https://render.com/docs/postgresql-creating-connecting) ·
[Postgres recovery](https://render.com/docs/postgresql-backups) · [Render pricing](https://render.com/pricing) ·
[Node versions on Vercel](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions) ·
[Node release schedule](https://nodejs.org/en/about/previous-releases) ·
[Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite) · [Vercel terms](https://vercel.com/legal/terms)
