# Putting the beta on your phone, free

```
Phone browser ──► Vercel project 1: the app (frontend/)
      │
      └─ access code ──► Vercel project 2: the API (vercel_app.py), Singapore
                                  │
                          Neon Free Postgres, Singapore ◄── refreshed from your computer
```

Cost: **₹0 a month**, no card. This is a small, non-commercial beta for invited testers. It is **not an
emergency service** and not production-ready. Limits were checked on 30 December 2026.
The paid Render setup is kept as a fallback: [DEPLOYMENT_RENDER.md](DEPLOYMENT_RENDER.md).

You need: this repository on GitHub, a [Neon](https://neon.com) account and a [Vercel](https://vercel.com)
account (choose **Hobby**, sign in with GitHub). Don't add a card or start a trial anywhere.

## Settings

| Name | Where | Value | Secret? |
|---|---|---|---|
| `DATABASE_URL` | API project | Neon **pooled** address (has `-pooler` in it) | **Yes** |
| `PAHADLINK_BETA_CODE` | API project | Your access code, 12+ characters | **Yes** |
| `PAHADLINK_CORS_ORIGINS` | API project | The app's address: `https://`, no path, no `/` at the end | No |
| `VITE_API_BASE` | App project | The API's address, same form | No, it is public |

The API won't start if one of its three is missing or wrong; the reason is in its Vercel log. It never
falls back to SQLite. **Never put a secret in a `VITE_` name**: those are built into the public page.

Make a code that is easy to type on a phone, and keep it in a password manager:

```powershell
.\venv\Scripts\python.exe -c "import secrets; a='abcdefghjkmnpqrstuvwxyz23456789'; print('-'.join(''.join(secrets.choice(a) for _ in range(4)) for _ in range(4)))"
```

## 1. Test, commit, push

```powershell
.\venv\Scripts\python.exe -m pytest -q
cd frontend; npm ci; npm run lint; npm run build; cd ..
git branch --show-current      # zero-cost-phone-beta
git add -A
git diff --cached --stat       # read it: no .db, .env, .log or data\field files
git commit -m "Prepare zero-cost phone beta"
git push -u origin zero-cost-phone-beta
```

The repository is public, so everything you push is too.

## 2. Create the database (Neon)

1. **New project**, plan **Free**, region **AWS Singapore**. The region can't be changed later.
2. In the compute settings, set the maximum size to **0.25 CU**, so the free hours last longest.
3. **Connect** shows the address. You need both forms, and both contain the password:
   - *Connection pooling* **on**: for Vercel (step 4).
   - *Connection pooling* **off**: for the commands on your computer (step 3).

Don't paste either into a chat, a file or a command.

**With the Neon command line instead** (this is how the current database was set up): `npm i -g neon@latest`,
then `neon init` and `neon deploy` in the project folder. `neon.ts` holds the 0.25 CU cap. Both addresses land in
`.env.local`, which git ignores: `DATABASE_URL` is the pooled one and `DATABASE_URL_UNPOOLED` the direct one.
`scripts\hosted.ps1` then uses the direct one by itself instead of asking.

`.env.local` is for this computer only. Vercel never sees it, so step 4 still needs `DATABASE_URL`.
Normal local use ignores it too and stays on SQLite. To run the hosted app here, on the **real** Neon data:

```powershell
$env:PAHADLINK_BETA_CODE = Read-Host "Access code"; $env:PAHADLINK_CORS_ORIGINS = "https://example.invalid"
.\venv\Scripts\python.exe -m uvicorn vercel_app:app --env-file .env.local
Remove-Item Env:PAHADLINK_BETA_CODE, Env:PAHADLINK_CORS_ORIGINS
```

## 3. Copy your data

```powershell
# Your local file first: makes a backup in backend\backups, then adds the new feedback table
.\venv\Scripts\python.exe -m backend.migrate_real_data
.\venv\Scripts\python.exe -m scripts.ingest refresh

# Then Neon. If it asks, paste the address WITHOUT -pooler.
powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 copy-preview
powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 copy
```

Read the preview first. The last line of the copy must say **Row counts match**.

- Your SQLite file is opened read-only and is not changed.
- Only pilot data is copied. Demo data, help requests, crash tests and messages stay on your computer, and so do the NDMA warnings and PWD closures.
- All rows go in one transaction: if anything fails, none are added.
- It refuses to run if the hosted database already has data. From then on Neon is the master copy; the two do not sync.

## 4. The API (Vercel project 1 of 2)

1. **Add New → Project** → this repository. Name it, for example, `pahadlink-api`. Leave **Root Directory** as it is.
2. Add the three API settings, for **Production** only. If you don't know the app's address yet, use `https://example.invalid`.
3. **Deploy.** This first one is built from `main`, so ignore the result, even an error.
4. **Settings → Environments → Production → Branch Tracking** → `zero-cost-phone-beta` → Save.
5. Deploy that branch: **Deployments → ⋯ → Create Deployment**, or push any commit to it.
6. Open `https://<your-api>.vercel.app/health`. It should show `"status":"ok"`.

If the build log shows `streamlit` or `scikit-learn` being installed, stop and report it: Vercel is reading
the wrong list. It should install the six packages in `pyproject.toml`.

## 5. The app (Vercel project 2 of 2)

1. **Add New → Project** → the same repository again. Name it, for example, `pahadlink`.
   **Root Directory: `frontend`**.
2. Setting: `VITE_API_BASE` = the API's address from step 4.
3. Deploy, set Branch Tracking and deploy the branch, exactly as in step 4.
4. Copy this project's production address. In the **API** project set `PAHADLINK_CORS_ORIGINS` to it, then
   **redeploy the API**: a changed setting only takes effect in a new deployment.

That address, for example `https://pahadlink.vercel.app`, is your public link.

**Recommended, free:** in the API project, **Firewall → New Rule**: rate limit, path starts with `/api/`,
120 requests per 60 seconds per IP. It stops someone guessing codes quickly.

## 6. Prove it is using Neon

```powershell
$api = "https://pahadlink-api.vercel.app"; $web = "https://pahadlink.vercel.app"     # yours
$head = @{ "X-Beta-Code" = (Read-Host "Access code") }

try { Invoke-RestMethod "$api/api/routes" } catch { $_.Exception.Response.StatusCode.value__ }   # 401
Invoke-RestMethod "$api/api/health/database" -Headers $head
(Invoke-RestMethod "$api/api/routes" -Headers $head).routes.Count                                # 12
(Invoke-WebRequest "$api/api/routes" -Headers ($head + @{ Origin = $web }) -UseBasicParsing).Headers["Access-Control-Allow-Origin"]
```

The second one must show `engine: postgresql`, `provider: neon`, `hosted: True`, `mode: pilot`. `sqlite`
is impossible there, because the API refuses to start with it. For a second proof, send feedback in the app and
look for it in Neon → **Tables → beta_feedback**.

## 7. Test on your phone

Use **mobile data, not your home Wi-Fi**, in Chrome on Android (Safari on iPhone).

- [ ] The link opens and asks for the code. A wrong code is refused.
- [ ] The first load after a quiet period works, even if it says the server is waking.
- [ ] The bottom bar is fully visible, nothing scrolls sideways, and tapping a box doesn't zoom the page.
- [ ] Home says **Partial check**, not Low Risk, and that warnings are not connected.
- [ ] **Help**: allow location, and the position is right. Then block it: the app says it doesn't know where you are.
- [ ] **SOS**: hold for 3 seconds. It says nobody has been contacted. Tapping *Call 112* opens the dialler; **don't press call**.
- [ ] The phone's Back button goes to the previous screen.
- [ ] Switch to हिन्दी. Ask a native speaker to check the Help and SOS wording.
- [ ] Aeroplane mode: an offline message appears and 112 and 108 stay visible.
- [ ] Send feedback from **About**.

To put it on the home screen: Chrome **⋮ → Add to Home screen**; Safari **Share → Add to Home Screen**.

## Running it

**Weather goes stale after 6 hours**, and the app then shows *Insufficient data*. That is honest, not broken.
Before a testing session, run this:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\hosted.ps1 refresh
```

**Why isn't it automatic?** GitHub's terms don't allow Actions to be used as part of a serverless
application or for work unrelated to building and testing the project, so running the beta's data feed there
might break them. Vercel's free schedule runs only once a day.

| Task | How |
|---|---|
| Update | Push to `zero-cost-phone-beta`. Both projects deploy by themselves. If the update adds a table or column, run `hosted.ps1 migrate` first |
| Change the code | Change `PAHADLINK_BETA_CODE` and redeploy the API. Every tester enters the new one |
| Close the beta at once | Change the code and redeploy the API |
| Undo a bad update | Vercel → Deployments → an older one → **Promote** |
| Restore data | Neon can go back 6 hours on the free plan. For anything older you need your own copy, so export `beta_feedback` from time to time |
| Read feedback | Neon → Tables → `beta_feedback` |

Delete testers' data when the beta ends, or when someone asks, in Neon's SQL Editor:

```sql
DELETE FROM help_requests;            -- positions rounded to about 1 km
DELETE FROM beta_feedback;
DELETE FROM community_reports WHERE source = 'app_user';
```

## If something is wrong

| You see | Likely cause |
|---|---|
| API page shows a server error | A setting is missing or wrong. The reason is in Vercel → API project → **Logs** |
| "server isn't reachable" in the app | `PAHADLINK_CORS_ORIGINS` isn't exactly the app's address, or the API wasn't redeployed after changing it |
| "database isn't available" | Neon is waking (try again), or its monthly hours are used up |
| Asked to log in to Vercel | That is a preview address. Use the production one |
| Everything says *Insufficient data* | Weather is older than 6 hours: run the refresh |

## Free limits

| Service | Limit | When it's reached |
|---|---|---|
| Vercel Hobby | 1 million requests, 4 CPU-hours and 100 GB a month. Non-commercial use only | The project is paused, not billed |
| Neon Free | 1 GB, 100 compute-hours (about 400 hours awake at 0.25 CU), 5 GB out a month. Sleeps after 5 minutes | The database stops until next month |
| Open-Meteo | Under 10,000 calls a day, non-commercial, credit required | Requests are refused |

None of them promises uptime. If the project ever earns money, Vercel Hobby and free Open-Meteo no longer apply.

Sources: [Vercel limits](https://vercel.com/docs/limits) · [Vercel terms](https://vercel.com/legal/terms) ·
[FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi) · [Neon plans](https://neon.com/pricing) ·
[Neon pooling](https://neon.com/docs/connect/connection-pooling) ·
[GitHub Actions terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features) ·
[Open-Meteo terms](https://open-meteo.com/en/terms)
