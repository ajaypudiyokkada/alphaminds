FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
# mysqlclient is only needed for the legacy MySQL export; skip it in the image
# (it needs system build libraries). Everything else installs from wheels.
RUN grep -v '^mysqlclient' requirements.txt > requirements.docker.txt \
    && pip install --no-cache-dir -r requirements.docker.txt

# PDF export of the MTQ summary uses headless Chromium (Playwright). Browsers live outside /root so any user can run them.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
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
