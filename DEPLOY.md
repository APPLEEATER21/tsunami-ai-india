# Deploy TsunamiAI India for free — beginner guide

**Time:** about 15 minutes. **Cost:** ₹0 / $0. **Card needed?** No.

This guide uses three free services:

| Piece | Free service | What it does |
|---|---|---|
| Code storage | **GitHub** (public repo) | Holds the code so Render can read it |
| Website | **Render** Free Web Service | Runs the Flask app + background scheduler on HTTPS |
| Database | **Neon** Free PostgreSQL | Keeps predictions, verified outcomes and the model version history |

> **Why not Firebase Hosting or GitHub Pages?** Those only host static HTML/CSS/JS. TsunamiAI India is a Python Flask app with a database and a 24/7 scheduler, so it needs a Python host. Render runs it directly from GitHub for free.
>
> **If you skip Neon:** the app still works using SQLite. Leave `DATABASE_URL` blank at the Render prompt. On Render's free plan the disk is temporary, so the public record resets whenever the service sleeps or redeploys. Add Neon later (Step 5) to make the record permanent.

Everything in this folder is already prepared: `render.yaml`, pinned `requirements.txt`, a Git commit on `main`, security headers, CSRF, rate limits, hashed admin login, and HTTPS-ready settings. Nothing secret is committed.

---

## Step 0 — Pick an admin password and make its hash

Open **PowerShell** in the project folder and run:

```powershell
cd D:\OpenCode\tsunami_predictor
python scripts/hash_password.py
```

Type an admin password of at least 12 characters (twice). It prints one line starting with `scrypt:32768:8:1$...`.

**Copy that whole line** — you will paste it into Render in Step 3. Do not save it in a file or commit it. (You do not need the plain password anywhere except your own password manager; log in to `/admin` with it later.)

<details>
<summary>If Python is not on your PATH</summary>

Install Python 3.12 from https://www.python.org/downloads/ and tick **“Add python.exe to PATH”**, then reopen PowerShell and rerun the command.

</details>

---

## Step 1 — Create a free Neon database (3 minutes, recommended)

1. Go to **https://neon.tech** and sign up (GitHub / Google / email).
2. Click **Create project** (or **New project**).
   - Project name: `tsunami-ai-india`
   - Postgres version: leave the default.
   - Region: pick the one closest to you and to Render’s **Singapore** region, e.g. **AWS Asia Pacific (Singapore)** or **Mumbai** if listed.
3. On the project dashboard, click **Connect** (top bar).
4. Keep the **Connection string** tab selected and copy the full string. It looks like:

   ```text
   postgresql://neondb_owner:AbC123...@ep-xxxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```

   - It begins with `postgresql://` — if you see `psql '...'` or `PGPASSWORD=...`, copy just the URL part.
   - Either the pooled (`-pooler`) or direct host works with this app. Pooled is fine.
5. Paste it into a temporary note (password manager or Notepad). **Treat it like a password** — it contains your database credentials.

Neon’s free plan needs no card and is enough for this prototype.

---

## Step 2 — Put the code on GitHub (2 minutes)

The local folder is already a Git repository with one commit on `main`. You only need to create an empty GitHub repo and push.

1. Sign up / log in at **https://github.com**.
2. Go to **https://github.com/new** and fill in:
   - **Repository name:** `tsunami-ai-india`
   - **Public** (important — public repos need no extra GitHub authorization in Render)
   - **Do NOT** tick “Add a README file”, “Add .gitignore” or “Choose a license”. The repo must be empty.
3. Click **Create repository**. You will see a “Quick setup” page with your repo URL.
4. In PowerShell (from `D:\OpenCode\tsunami_predictor`) run these two commands, replacing `YOUR-GITHUB-USERNAME` with your GitHub username:

   ```powershell
   git remote add origin https://github.com/YOUR-GITHUB-USERNAME/tsunami-ai-india.git
   git push -u origin main
   ```

5. A **Git Credential Manager** window opens: choose **Sign in with your browser** → sign in to GitHub → **Authorize**. Git for Windows is already installed on this machine with that helper, so no password or token typing should be needed.
6. Wait for the push to finish (`branch 'main' set up to track 'origin/main'`), then refresh the GitHub page. You should see `app`, `models`, `render.yaml`, `DEPLOY.md`, etc.
7. GitHub Actions (**CI / Security**) will start automatically on the first push. After 2–4 minutes it should show green checks. You can watch it under the repo’s **Actions** tab; deployment does not need to wait for it.

> **Push failed with `remote origin already exists`?** You already added a remote before. Run `git remote set-url origin https://github.com/YOUR-GITHUB-USERNAME/tsunami-ai-india.git` and push again.
>
> **Push failed with `Authentication failed` / asks for a password?** GitHub no longer accepts account passwords over HTTPS. Either click **Sign in with your browser** if the credential window appears, or install **GitHub Desktop** (https://desktop.github.com), sign in, choose **File → Add local repository** → select `D:\OpenCode\tsunami_predictor`, then **Publish repository** (untick “Keep this code private”). The default branch/remote must match; skip the `git remote add` command if you use GitHub Desktop.

---

## Step 3 — Deploy on Render (5 minutes, one click)

1. Go to **https://dashboard.render.com/register** and sign up with GitHub (easiest) or email.
2. In the Render Dashboard click **New +** (top right) → **Blueprint**.
3. Click **Connect GitHub** / **Configure account** if asked, authorize Render to read your repositories, then choose **`tsunami-ai-india`** and click **Connect**.
4. Render reads `render.yaml` and shows the Blueprint name and one free Web Service: **`tsunami-ai-india`** — Free plan, Singapore region, auto-deploy on every push.
5. Fill the two prompted environment variables:
   - **`ADMIN_PASSWORD_HASH`** → paste the `scrypt:...` line from Step 0.
   - **`DATABASE_URL`** → paste the Neon `postgresql://...` string from Step 1.
     - *(Or leave it blank to start in SQLite mode; see Step 5 to add Neon later.)*
   - `SECRET_KEY` is generated automatically by Render and `FORCE_HTTPS=1`, `TRUST_PROXY=1`, `PYTHON_VERSION=3.12.6` come from `render.yaml`. You do not need to touch them.
6. Click **Deploy Blueprint** (or **Approve** → **Deploy**).
7. Watch the deploy logs. The first build installs pinned packages and takes roughly **3–6 minutes**.
   - Build succeeds when the log ends with `Booting worker with pid ...` and Render shows **Live**.
   - The health check is `/health`.

Your site URL appears at the top of the service page: usually **`https://tsunami-ai-india.onrender.com`**. If that name is already taken, Render adds a short suffix — use whatever exact URL it shows.

---

## Step 4 — Verify it works

1. Open `https://YOUR-APP.onrender.com`.
   - **First visit after 15+ minutes of no traffic** takes about **1 minute** while Render spins the service back up (Render shows a loading page). This is normal on the free plan.
   - Give the scheduler 10–30 seconds after boot to fetch feeds; the home page and live monitor fill in with real USGS/EMSC/GDACS/NOAA events. The site is intentionally honest when a source is unreachable.
2. Open `https://YOUR-APP.onrender.com/health` — you should see JSON with `"status": "ok"`.
3. Open `https://YOUR-APP.onrender.com/performance` — the baseline model metrics from `models/metrics.json` should show.
4. Open `https://YOUR-APP.onrender.com/admin`, log in as username **`admin`** with the password you chose in Step 0.
   - Try **Sync** or **Verify**; a success toast should appear.
   - If you see “Too many attempts” / 429, wait 5 minutes (login limit is 10 attempts per 5 minutes) or restart the service from Render (**Manual Deploy → Restart service**).
5. Check that HTTPS is enforced: visit `http://YOUR-APP.onrender.com` — Render redirects to `https://`.
6. **Persistence check (if you used Neon):** after the scheduler has stored a prediction (visible on `/dashboard` or `/admin`), go to Render → your service → **Manual Deploy → Restart service**. After it comes back, the same stored predictions and verified counts should still be there. With SQLite only, they reset on restart — that is expected.

> **Never treat this prototype as an official warning service.** For real warnings, follow INCOIS, IMD and NDMA (links are in the footer and home page).

---

## Step 5 — Day-2 tasks

### Add Neon later (if you left `DATABASE_URL` blank)

1. Create the Neon project as in Step 1 and copy its connection string.
2. Render Dashboard → **`tsunami-ai-india`** service → **Environment** → **Add Environment Variable**:
   - Key: `DATABASE_URL`
   - Value: your `postgresql://...` string
3. Click **Save Changes**. Render restarts the service; the app creates its tables automatically on boot. Existing SQLite data is not migrated — it starts a fresh PostgreSQL record.

> Do **not** use Render’s own free Postgres for long-term storage: Render deletes free Postgres databases 30 days after creation. Neon’s free plan does not have that 30-day cutoff.

### Change the admin password

1. Run `python scripts/hash_password.py` again and copy the new line.
2. Render → service → **Environment** → edit **`ADMIN_PASSWORD_HASH`** → paste → **Save Changes**.
3. The app restarts and the old password stops working immediately.

### Update the site

```powershell
cd D:\OpenCode\tsunami_predictor
git add -A
git commit -m "Describe what changed"
git push
```

Render deploys the new commit automatically. Watch progress in Render → **Logs** / **Events**.

### View logs and restart

Render Dashboard → **`tsunami-ai-india`** → **Logs** shows app output (`[model] loaded ...`, `Background scheduler started ...`, request lines). **Manual Deploy → Restart service** reboots it. If you changed code/config, push or save env vars instead.

### Optional: keep it awake (already wired, nothing to sign up for)

Render free web services sleep after 15 minutes without inbound traffic. This repo includes `.github/workflows/keepalive.yml`, a GitHub Actions schedule that requests `/health` every 5 minutes (and can be run manually from the repo's **Actions** tab → **Keep awake** → **Run workflow**).

- It needs no accounts, keys or configuration: GitHub Actions are free for public repositories, and the workflow only reads the public `/health` endpoint.
- GitHub disables scheduled workflows after 60 days with no repository activity (it emails you; any push re-enables it, or open **Actions → Keep awake → Run workflow**).
- To turn it off, delete `.github/workflows/keepalive.yml` (or disable it in **Actions**), commit and push.
- A single always-on free service uses about 744 of Render's 750 free instance hours in a 31-day month. Do not add a second always-on free service to the same Render workspace without checking usage.

Prefer an external monitor? A free https://uptimerobot.com account works too: **Add New Monitor** → type **HTTPS**, URL `https://YOUR-APP.onrender.com/health`, interval **5 minutes**.

You can skip all of this if you do not mind the ~1-minute cold start on the first visit.

### Optional: free custom domain

Render gives you `https://YOUR-APP.onrender.com` with HTTPS. A proper custom TLD cannot be registered free, but legitimate free subdomains exist:

- **DuckDNS** (free `*.duckdns.org`): create a subdomain at https://www.duckdns.org, then in Render → service → **Settings → Custom Domains → Add Custom Domain** enter `<name>.duckdns.org`, and follow Render’s DNS instructions (point the CNAME to your `onrender.com` host). HTTPS is issued automatically.
- **is-a.dev** (free `*.is-a.dev`): open a PR using the template in `domain/is-a.dev.json` at https://github.com/is-a-dev/register once you have a CNAME target; after merge, add the domain in Render.

Avoid Freenom and similar “free TLD” sites.

---

## Safety notes (what is already protected)

- **No secrets in Git:** `.env`, local database files, `.taste-skill/` state and zip archives are ignored; the scanned commit contains only placeholder test values.
- **Admin login:** password is stored only as a Werkzeug scrypt hash (`ADMIN_PASSWORD_HASH`); sessions use secure, HttpOnly, SameSite=Lax cookies; login/actions are rate-limited; CSRF tokens protect every state-changing form and admin request.
- **Headers:** CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, Referrer-Policy, Permissions-Policy, COOP; HSTS when `FORCE_HTTPS=1`.
- **HTTPS:** Render terminates TLS and redirects HTTP → HTTPS. `FORCE_HTTPS=1` + `TRUST_PROXY=1` make Flask mark cookies secure and read the real visitor IP from Render’s proxy.
- **Never paste secrets into chat, issues, commits or screenshots.** `DATABASE_URL` contains a live password; the admin hash should stay private too.
- **Free plan reality:** the service can restart or sleep at any time, has 0.1 CPU / 512 MB RAM, and is a research prototype — not a high-availability or official warning system. Keep the “not an official warning service” copy and INCOIS/IMD/NDMA links intact.
- **Retraining on the free instance:** the scheduler may retrain after enough verified feedback; manual **Retrain** in `/admin` is heavy on 0.1 CPU / 512 MB RAM and may time out. Trained models are saved in PostgreSQL (`model_artifact`) when Neon is connected, so they survive restarts. Avoid pressing **Retrain** on the free instance unless you accept a slow request or restart.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Render shows **Live** but first page load hangs ~1 min | Free service was asleep | Normal. Wait; the included **Keep awake** workflow or UptimeRobot prevents this. |
| Home/monitor show **0 live events**, “Waiting for the first scheduler scan”, yet `/monitor` Activity log shows successful scans | Render's default `GUNICORN_CMD_ARGS` includes `--preload`, so the scheduler thread runs in gunicorn's master process and the web worker never sees its in-memory feed cache | Keep the `GUNICORN_CMD_ARGS: --access-logfile -` override from `render.yaml` (no `--preload`). If you changed the start command manually, remove `--preload` and set this env var in Render → Environment. |
| Deploy log: `No matching distribution found` / build failed | requirements or network hiccup | Click **Manual Deploy → Deploy latest commit** to rebuild. Requirements are pinned to tested versions with Linux wheels. |
| App crashes on boot mentioning `psycopg2` or connection refused | Wrong/expired `DATABASE_URL`, or Neon project paused | In Neon, copy a fresh connection string (`postgresql://...`, include `?sslmode=require`), paste into Render → Environment → `DATABASE_URL`, Save. Or remove `DATABASE_URL` to fall back to SQLite. |
| `/admin` says “Too many attempts” or returns 429 | Login/action rate limit (10 attempts per 5 min) | Wait 5 minutes or **Restart service** in Render. |
| GitHub push asks for a password or is rejected | HTTPS password auth is disabled / credential prompt dismissed | Use the browser sign-in in Git Credential Manager, or GitHub Desktop as described in Step 2. |
| Render Blueprint says repo has no `render.yaml` | Wrong repo/branch or `render.yaml` missing from GitHub root | Make sure the repo root on `main` shows `render.yaml`; re-run the push from Step 2. |
| Blank env field in Blueprint | `sync: false` fields are optional | Leave `DATABASE_URL` blank for SQLite; `ADMIN_PASSWORD_HASH` should be filled, or admin login will be locked (no password set). |
| Forgot admin password | Only the hash is stored | Generate a new hash (Step 0) and update `ADMIN_PASSWORD_HASH` in Render → Environment → Save. |
| Site works but data reset after sleep/restart | SQLite on Render’s ephemeral disk | Add Neon `DATABASE_URL` (Step 5). |
| Emails/billing worry | Free plan has no card on file for free web services | If outbound bandwidth/build minutes are exceeded, Render suspends free services for the month; it does not silently bill without a payment method. Keep an eye on usage in Dashboard → Billing. |

## What was tested locally

- `python -m pytest tests -q` → **11 passed** (with `ADMIN_PASSWORD` unset).
- `python scripts/smoke_test.py http://127.0.0.1:5000` → **RESULT: ALL PASS** against SQLite.
- The same smoke test against **PostgreSQL** (embedded PostgreSQL server via `DATABASE_URL`) → **RESULT: ALL PASS** (tables, predictions, admin login, verify, activity, API).
- Dependency set resolves to prebuilt **manylinux x86_64 cp312 wheels** for Python 3.12 (Render’s runtime).
- Local server checks: no console errors/overflow at 320–1440 px, predict + admin flows, CSRF guard, themed 404.

Actual cloud activation (GitHub push, Render account, Neon account) is the only part this guide cannot do for you, because it requires signing in to your accounts.
