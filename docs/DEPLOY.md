# AlphaMinds — production deploy

Stack: **nginx (host, TLS) → 127.0.0.1:8010 → gunicorn (Docker) → PostgreSQL (Docker)**.
Static files (landing CSS/JS/images, branding, favicons, admin) are served by **WhiteNoise inside the backend container**; nginx only proxies. Nothing else is published: the DB has no host port.

Docker project name `alphaminds`; containers `alphaminds_backend` / `alphaminds_db`; volume `alphaminds_pgdata`; network `alphaminds_internal`.

Replace `example.com` and `/srv/alphaminds` with your values.

## 0. Prerequisites

```bash
docker --version && docker compose version
sudo nginx -v && certbot --version
# the host port must be free (change it in docker-compose.yml AND the nginx config if not)
sudo ss -ltnp | grep ':8010' || echo "8010 free"
```

DNS: an `A` record for `example.com` (and `www`) pointing at the server.

## 1. Clone

```bash
sudo mkdir -p /srv/alphaminds && sudo chown $USER /srv/alphaminds
git clone https://github.com/ajaypudiyokkada/alphaminds.git /srv/alphaminds
cd /srv/alphaminds
git log --oneline -1        # confirm you are on main
```

## 2. Environment file

```bash
cp backend/.env.example backend/.env
python3 -c "import secrets; print(secrets.token_urlsafe(64))"   # use as SECRET_KEY
nano backend/.env
chmod 600 backend/.env
```

Set at least:

```
SECRET_KEY=<generated above>
DEBUG=False
ALLOWED_HOSTS=example.com,www.example.com
CSRF_TRUSTED_ORIGINS=https://example.com,https://www.example.com
DB_ENGINE=django.db.backends.postgresql
DB_NAME=alphaminds
DB_USER=alphaminds
DB_PASSWORD=<new strong password — not the one used in development>
CORS_ALLOWED_ORIGINS=https://example.com
CORS_ALLOW_ALL_ORIGINS=False
JWT_ACCESS_LIFETIME_MINUTES=60
JWT_REFRESH_LIFETIME_DAYS=7
```

Also set the public contact details and the Turnstile keys (see below). Empty `CONTACT_*` lines are hidden on the site; empty Turnstile keys switch the spam check off, so set them in production.

```
CONTACT_EMAIL=...   CONTACT_PHONE=...   CONTACT_WHATSAPP=9198xxxxxxxx   CONTACT_ADDRESS=...   CONTACT_MAPS_URL=...   CONTACT_HOURS=...
TURNSTILE_SITE_KEY=...
TURNSTILE_SECRET_KEY=...
```

**Creating the Turnstile keys (free, no DNS move needed):** sign in at dash.cloudflare.com, open **Turnstile** in the left menu, click **Add widget**, name it `AlphaMinds enquiry`, add the hostnames `thealphaminds.com`, `www.thealphaminds.com`, `thealphaminds.in` and `www.thealphaminds.in` (add `localhost` too if you want to test with real keys locally), choose widget mode **Managed**, and create it. Copy the **Site Key** into `TURNSTILE_SITE_KEY` and the **Secret Key** into `TURNSTILE_SECRET_KEY`, then restart the backend container.

`DB_HOST`/`DB_PORT` are overridden by compose (`db:5432`). With `DEBUG=False`, session/CSRF cookies are `Secure` and `X-Forwarded-Proto` is trusted, so the site must be reached over HTTPS (step 8).

## 3. Start the stack

```bash
cd /srv/alphaminds
docker compose --env-file backend/.env up -d --build
docker compose --env-file backend/.env ps
docker compose --env-file backend/.env logs -f backend      # Ctrl-C when you see gunicorn "Listening at"
curl -sI http://127.0.0.1:8010/ | head -1
```

The backend command runs `migrate --noinput` on every start, then gunicorn. `collectstatic` already ran during the image build (see step 6).

## 4. Load the data (`backup/mysql_dump.json`)

The dump is **not in git** (`backup/` is ignored and excluded from the image) and it contains password hashes. Copy it from your machine:

```bash
# on your PC (from the repo root)
scp backend/backup/mysql_dump.json user@SERVER:/tmp/mysql_dump.json
```

```bash
# on the server
cd /srv/alphaminds
docker cp /tmp/mysql_dump.json alphaminds_backend:/tmp/mysql_dump.json
docker compose --env-file backend/.env exec backend python manage.py loaddata /tmp/mysql_dump.json
# expected: Installed 595 object(s) from 1 fixture(s)

# the dump predates the AlphaMinds Method: apply the pillar names, metric kinds and Elite template (safe to repeat)
docker compose --env-file backend/.env exec backend python manage.py seed_method
# expected: "KPIs: {'domains_changed': 5, ...}" and a table of 5 pillars (docs/METHOD.md)

docker compose --env-file backend/.env exec backend rm /tmp/mysql_dump.json
shred -u /tmp/mysql_dump.json
```

Load into a freshly migrated, empty database only. If `loaddata` fails midway, nothing is kept (it runs in one transaction) — fix the error and re-run.

## 5. Admin user

The dump already contains 4 users. Create an extra superuser only if you need one:

```bash
docker compose --env-file backend/.env exec backend python manage.py createsuperuser
```

After loading, rotate credentials carried over from development:

```bash
docker compose --env-file backend/.env exec backend python manage.py changepassword player.a
docker compose --env-file backend/.env exec backend python manage.py changepassword <your-admin-username>
```

## 6. Static files

Static files are collected into the image at build time (`RUN python manage.py collectstatic` in `backend/Dockerfile`) and served by WhiteNoise with hashed, compressed names. To re-run manually, or after changing static files without rebuilding:

```bash
docker compose --env-file backend/.env exec backend python manage.py collectstatic --noinput
```

Normally just rebuild: `docker compose --env-file backend/.env up -d --build`.

Verify:

```bash
curl -sI http://127.0.0.1:8010/static/landing/branding/favicon.ico | head -1     # 200
curl -s  http://127.0.0.1:8010/ | grep -o '/static/landing/css/[^"]*'            # hashed overrides/main css
```

## 7. nginx site (HTTP first; certbot adds TLS)

`/etc/nginx/sites-available/alphaminds`:

```nginx
server {
    listen 80;
    listen [::]:80;
    server_name example.com www.example.com;

    client_max_body_size 32m;

    location / {
        proxy_pass http://127.0.0.1:8010;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/alphaminds /etc/nginx/sites-enabled/alphaminds
sudo nginx -t && sudo systemctl reload nginx
```

## 8. HTTPS (certbot)

```bash
sudo certbot --nginx -d example.com -d www.example.com --redirect
sudo certbot renew --dry-run
```

Certbot adds the `listen 443 ssl` block and the 80→443 redirect, keeping the `proxy_set_header` lines (so `X-Forwarded-Proto https` reaches Django).

## 9. Smoke test

```bash
curl -sI https://example.com/ | head -1                  # 200
curl -sI http://example.com/  | head -2                  # 301 -> https
curl -sI https://example.com/static/landing/css/main.css | head -1
```

In a browser: landing page renders with the logo and favicon, **Enquire Now** reaches the login page, login works (needs `CSRF_TRUSTED_ORIGINS`), `/admin/` opens. Mobile app: point `EXPO_PUBLIC_API_URL` (or the app's API base) at `https://example.com/api/v1`.

## Updating later

```bash
cd /srv/alphaminds && git pull
docker compose --env-file backend/.env up -d --build      # rebuilds, re-collects static, migrates
```

Notes for portal releases: the compiled stylesheet (`backend/core/static/portal/css/portal.css`) and HTMX are committed, so the server needs **no Node**. A release may include a database migration; it runs automatically when the backend container starts. See `backend/frontend/tailwind/README.md` for rebuilding the CSS after template changes.

## Operations

```bash
docker compose --env-file backend/.env logs --tail=100 backend
docker compose --env-file backend/.env exec db psql -U alphaminds -d alphaminds
# backup
docker compose --env-file backend/.env exec -T db pg_dump -U alphaminds alphaminds | gzip > ~/alphaminds-$(date +%F).sql.gz
docker compose --env-file backend/.env down            # stop (data kept in volume alphaminds_pgdata)
```

Never run `docker compose --env-file backend/.env down -v` unless you intend to delete the database.

## Optional hardening (not enabled)

- HSTS: once HTTPS is confirmed stable, add `add_header Strict-Transport-Security "max-age=31536000" always;` in the nginx 443 block (or set `SECURE_HSTS_SECONDS` in settings).
- Email uses the console backend; configure SMTP in `settings.py` before relying on password-reset or enquiry mails.

## MTQ release checklist (summary, PDF, report upload, mentors)

1. **Rebuild the image** (`docker compose --env-file backend/.env up -d --build`). It now installs Chromium
   (`playwright install --with-deps chromium`, about 400 MB more, slower first build) and new Python packages
   (`playwright`, `pdfplumber`, `python-docx`, `Pillow`, `PyYAML`). The Docker build has not been run on the dev machine
   (no Docker there): watch the first build.
2. **Migrations run by themselves** on start (`migrate` is in the compose command). New ones: `orgs.0003` (licence number on
   the staff profile), `athletes.0005` and `0006` (mentor assignments and the "Mentor" group), `assessments.0006` (MTQ
   assessments), `programs.0009` and `0010` (summary fields, reports linked to assessments). Nothing to seed.
3. **Environment variables: none are required.** `PRIVATE_MEDIA_ROOT` is already set by the compose file and now matters more:
   uploaded AQR reports and imported summaries live there, so the `alphaminds_private_media` volume must persist and be backed
   up. Optional: `MTQ_CONTENT_LIBRARY` to point at another copy of the content library YAML (default is the one in the image).
4. **nginx:** a report upload can carry 3 PDFs of up to 10 MB each, so set `client_max_body_size 32m;` in the server block
   (older sample values of 10m or 12m are too small for a full upload) and reload nginx.
5. **Memory:** each PDF render starts a headless Chromium (about 300 to 500 MB while it runs) and the compose file gives it
   `shm_size: 512m`. Plan for at least 2 GB of RAM with 3 gunicorn workers, and consider `--timeout 60`.
6. **Fonts:** the image has no Inter, so the PDF falls back to the system sans-serif (slightly different look from a laptop).
   To match, add a font package in the Dockerfile.
7. **First-time data in the admin:** put each assessor's MTQ licence number on their staff profile (a summary cannot be approved
   without it), and create mentors (a user in the "Mentor" group plus assignments under Athletes > Mentor assignments).
   The MTQPlus and AQR logos are in the repository (`backend/core/static/branding/partners/`), so they ship in the image.
8. **Check after deploy:** log in as staff, upload a report on an athlete page, create the summary draft, preview it, download
   the PDF (it must be one A4 landscape page).

## MTQPlus consolidation (one session per assessment)

This release merges the split MTQ sessions (Overall / Control / Commitment / Challenge / Confidence) into one MTQPlus session.
The migrations do it on `migrate` (data only, nothing deleted). To see the effect, run on the server before and after:

```bash
docker compose --env-file backend/.env exec backend python manage.py list_mtq_sessions --all
```

After the upgrade each athlete should show ONE active MTQPlus session per assessment day; the merged ones are marked
`[inactive: merged]` (use `--all` to see them). On a **fresh** server, `seed_method` after `loaddata` does the same.
If the Elite template's baseline personality requirement was edited in the admin, check it now lists the single "MTQPlus" protocol.

## Private file storage (MTQ reports)

Uploaded MTQ report PDFs are stored in `PRIVATE_MEDIA_ROOT`, outside static and media, with random file names. No URL
maps to the folder; files are only read through `/staff/reports/<id>/download/` (permission-checked and logged).

On the server:

1. `docker-compose.yml` already mounts the named volume `alphaminds_private_media` at `/app/private_media` and sets
   `PRIVATE_MEDIA_ROOT=/app/private_media`. Without the volume, reports are lost on every rebuild.
2. **Do not** point nginx (or WhiteNoise) at this folder, and do not add it to `MEDIA`/`STATIC` settings. nginx only
   proxies to `127.0.0.1:8010`; keep it that way.
3. In the nginx server block set `client_max_body_size 32m;` (a report upload is up to 3 PDFs of 10 MB; the default 1 MB rejects them)
   and reload nginx. If gunicorn times out on slow uploads, raise `--timeout` above the default 30 s.
4. The directory must be writable by the container user (the image runs as root, so a named volume works as is). If you
   use a host folder instead, `chown` it to match and keep it `chmod 700`.
5. **Back it up** together with the database, for example:
   `docker run --rm -v alphaminds_private_media:/d -v "$PWD":/b alpine tar czf /b/private_media_$(date +%F).tgz -C /d .`
   The files contain personal data: store the archive encrypted and never in git.
6. Local development uses `backend/private_media/` (git-ignored) when `PRIVATE_MEDIA_ROOT` is not set.

