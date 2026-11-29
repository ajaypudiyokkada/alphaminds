from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
    CSRF_TRUSTED_ORIGINS=(list, []),
    SECURE_COOKIES=(bool, None),
    SECURE_SSL_REDIRECT=(bool, False),
    DB_ENGINE=(str, 'django.db.backends.mysql'),
    DB_HOST=(str, '127.0.0.1'),
    DB_PORT=(str, '3306'),
    CORS_ALLOWED_ORIGINS=(list, []),
    CORS_ALLOW_ALL_ORIGINS=(bool, False),
    JWT_ACCESS_LIFETIME_MINUTES=(int, 60),
    JWT_REFRESH_LIFETIME_DAYS=(int, 7),
    CONTACT_EMAIL=(str, ''),
    CONTACT_PHONE=(str, ''),
    CONTACT_WHATSAPP=(str, ''),
    CONTACT_ADDRESS=(str, ''),
    CONTACT_MAPS_URL=(str, ''),
    CONTACT_HOURS=(str, ''),
    TURNSTILE_SITE_KEY=(str, ''),
    TURNSTILE_SECRET_KEY=(str, ''),
    PRIVATE_MEDIA_ROOT=(str, ''),
    MTQ_CONTENT_LIBRARY=(str, ''),
)
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY = env('SECRET_KEY')
DEBUG = env('DEBUG')
ALLOWED_HOSTS = env('ALLOWED_HOSTS')
CSRF_TRUSTED_ORIGINS = env('CSRF_TRUSTED_ORIGINS')  # e.g. https://app.example.com

# ── HTTPS / reverse proxy (production) ────────────────────────────────────────
# nginx terminates TLS and forwards X-Forwarded-Proto. Cookies are Secure whenever
# DEBUG is off; set SECURE_COOKIES=False only to test a DEBUG=False build over plain http.
_secure = env('SECURE_COOKIES') if env('SECURE_COOKIES') is not None else not DEBUG
SESSION_COOKIE_SECURE = _secure
CSRF_COOKIE_SECURE = _secure
if _secure:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = env('SECURE_SSL_REDIRECT')  # nginx already redirects 80 -> 443

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'rest_framework',
    'rest_framework_simplejwt.token_blacklist',
    'drf_spectacular',
    'corsheaders',
    'core',
    'orgs',
    'sports',
    'athletes',
    'kpis',
    'assessments',
    'profiles',
    'programs',
    'frontend',
    'api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'alphaminds.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'frontend.portal.portal',
            ],
        },
    },
]

WSGI_APPLICATION = 'alphaminds.wsgi.application'
ASGI_APPLICATION = 'alphaminds.asgi.application'

DATABASES = {
    "default": {
        "ENGINE": env('DB_ENGINE'),
        "NAME": env('DB_NAME'),
        "USER": env('DB_USER'),
        "PASSWORD": env('DB_PASSWORD'),
        "HOST": env('DB_HOST'),
        "PORT": env('DB_PORT'),
    }
}

if DATABASES['default']['ENGINE'] == 'django.db.backends.mysql':
    DATABASES['default']['OPTIONS'] = {'charset': 'utf8mb4'}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "core" / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "core.storage.LenientManifestStaticFilesStorage"},
}

# Private uploads (MTQ reports). NOT under static or media: no URL maps to this folder, so a file can only be
# read through a permission-checked view. In Docker, mount a volume here (see docs/DEPLOY.md).
PRIVATE_MEDIA_ROOT = Path(env('PRIVATE_MEDIA_ROOT') or BASE_DIR / "private_media")

# Content library for the MTQPlus athlete summary (rules, wording, disclaimer). Editable YAML, no code change needed.
MTQ_CONTENT_LIBRARY = Path(env('MTQ_CONTENT_LIBRARY') or BASE_DIR / "programs" / "content" / "mtq_content_library_v0.1.yaml")

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_REDIRECT_URL = "/dashboard/"  # role router: athlete home or staff home
LOGOUT_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

# ── Django REST Framework ─────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {"lead_create": "5/hour"},
}

SPECTACULAR_SETTINGS = {
    "TITLE": "AlphaMinds API",
    "DESCRIPTION": "API used by the AlphaMinds athlete mobile app.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "ENUM_NAME_OVERRIDES": {
        "EnrollmentStatusEnum": "core.choices.EnrollmentStatusChoices",
        "SessionStatusEnum": "core.choices.AssessmentSessionStatusChoices",
    },
}

# ── Simple JWT ────────────────────────────────────────────────────────────────
from datetime import timedelta

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env('JWT_ACCESS_LIFETIME_MINUTES')),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env('JWT_REFRESH_LIFETIME_DAYS')),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# ── CORS ──────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = env('CORS_ALLOWED_ORIGINS')
CORS_ALLOW_ALL_ORIGINS = env('CORS_ALLOW_ALL_ORIGINS')  # dev only — tighten in production

# ── Email ─────────────────────────────────────────────────────────────────────
# Change to smtp backend + credentials for production
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "noreply@thealphaminds.com"

# ── Public contact details (shown on /enquire/ and /contact/; empty values are hidden) ──
CONTACT_EMAIL = env('CONTACT_EMAIL')
CONTACT_PHONE = env('CONTACT_PHONE')
CONTACT_WHATSAPP = env('CONTACT_WHATSAPP')  # digits with country code, e.g. 919876543210
CONTACT_ADDRESS = env('CONTACT_ADDRESS')
CONTACT_MAPS_URL = env('CONTACT_MAPS_URL')
CONTACT_HOURS = env('CONTACT_HOURS')

# ── Cloudflare Turnstile (bot check on /enquire/). Both empty = check skipped, with a warning (local dev) ──
TURNSTILE_SITE_KEY = env('TURNSTILE_SITE_KEY')
TURNSTILE_SECRET_KEY = env('TURNSTILE_SECRET_KEY')
