# Pinned to Debian 12 (bookworm): Playwright's tested, supported Linux for --with-deps. The bare 'slim' tag follows the
# newest Debian and can change underneath the build.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
# mysqlclient is only needed for the legacy MySQL export; skip it in the image
# (it needs system build libraries). Everything else installs from wheels.
RUN grep -v '^mysqlclient' requirements.txt > requirements.docker.txt \
    && pip install --no-cache-dir -r requirements.docker.txt

# PDF export of the MTQ summary uses headless Chromium (Playwright). Browsers live outside /root so any user can run them.
# Playwright's own node driver needs libatomic1, which the slim image does not have, and it needs ca-certificates to
# download Chromium. Install them BEFORE `playwright install`; --with-deps then adds Chromium's own libraries and fonts.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN playwright install --with-deps chromium

COPY . .

# collectstatic imports settings, which needs every env var that has no default.
# These are throwaway build-time values only; real values come from backend/.env at runtime.
RUN SECRET_KEY=build-only DEBUG=False \
    DB_ENGINE=django.db.backends.sqlite3 DB_NAME=/tmp/build.db \
    DB_USER=build DB_PASSWORD=build DB_HOST=localhost DB_PORT=5432 \
    ALLOWED_HOSTS=localhost CSRF_TRUSTED_ORIGINS=https://localhost \
    python manage.py collectstatic --noinput

EXPOSE 8000
CMD ["gunicorn", "alphaminds.wsgi:application", "--bind", "0.0.0.0:8000"]
