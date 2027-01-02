"""
CampusMart settings.

Every value that differs between machines (secrets, hosts, database, OAuth
credentials) is read from environment variables. During development those
variables come from a `.env` file in the project root (see `.env.example`).
Nothing secret is hardcoded here.
"""

import base64
import hashlib
import os
import secrets
import sys
import warnings
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env (does not override variables already set by the process manager).
load_dotenv(BASE_DIR / ".env")

TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"
ON_VERCEL = bool(os.environ.get("VERCEL"))  # set by Vercel itself


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG or TESTING:
        # Throwaway key so a fresh checkout can run tests / the dev server.
        SECRET_KEY = secrets.token_urlsafe(50)
        if not TESTING:
            warnings.warn("DJANGO_SECRET_KEY is not set; using a temporary key.")
    else:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set (see .env.example)."
        )

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
# The addresses Vercel gives this deployment.
for _name in ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL"):
    ALLOWED_HOSTS += env_list(_name)

# Public origins (scheme + host) that may POST forms, e.g.
# "https://campusmart.example.edu". Without this, Django's CSRF origin check
# rejects every form submission behind a reverse proxy with HTTP 403.
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.sites",
    # Auth extras
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    # CampusMart apps
    "accounts",
    "store",
    "cart",
    "orders",
    "chat",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "store.context_processors.site",
                "cart.context_processors.cart",
                "chat.context_processors.chat",
                "accounts.context_processors.student",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------------------
# Database
# DATABASE_URL (set by Vercel's database integration) wins if present. Otherwise
# DB_ENGINE: sqlite (default, development), mysql (MariaDB/MySQL), postgresql
# ---------------------------------------------------------------------------
DATABASE_URL = os.environ.get("DATABASE_URL", "")
DB_ENGINE = os.environ.get("DB_ENGINE", "sqlite").lower()
DB_CONN_MAX_AGE = int(os.environ.get("DB_CONN_MAX_AGE", "60"))

if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=DB_CONN_MAX_AGE,
            conn_health_checks=True,
            # Hosted PostgreSQL is reached through a pooler that lacks these.
            disable_server_side_cursors=True,
        )
    }
elif ON_VERCEL and DB_ENGINE == "sqlite":
    raise ImproperlyConfigured(
        "DATABASE_URL must be set on Vercel: SQLite data would be lost there."
    )
elif DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("DB_NAME") or BASE_DIR / "db.sqlite3",
        }
    }
elif DB_ENGINE in {"mysql", "mariadb", "postgresql", "postgres"}:
    backend = "mysql" if DB_ENGINE in {"mysql", "mariadb"} else "postgresql"
    DATABASES = {
        "default": {
            "ENGINE": f"django.db.backends.{backend}",
            "NAME": os.environ.get("DB_NAME", "campusmart"),
            "USER": os.environ.get("DB_USER", ""),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", ""),
            "CONN_MAX_AGE": DB_CONN_MAX_AGE,
        }
    }
    if backend == "mysql":
        DATABASES["default"]["OPTIONS"] = {"charset": "utf8mb4"}
else:
    raise ImproperlyConfigured(f"Unsupported DB_ENGINE: {DB_ENGINE}")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTHENTICATION_BACKENDS = [
    "accounts.backends.EmailBackend",
    # Usernames, used only by staff on the admin login page.
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "store:home"
LOGOUT_REDIRECT_URL = "store:home"

SITE_ID = 1

# allauth is used only for "Continue with College Google Account". E-mail
# and password auth uses Django's own views (accounts app).
SOCIALACCOUNT_ONLY = True
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_LOGIN_METHODS = {"username"}
ACCOUNT_SIGNUP_FIELDS = ["username*", "email*"]
ACCOUNT_USER_DISPLAY = "accounts.students.display_name"
SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_LOGIN_ON_GET = False  # Login starts with a CSRF-protected POST.
SOCIALACCOUNT_ADAPTER = "accounts.adapters.CollegeSocialAccountAdapter"
SOCIALACCOUNT_STORE_TOKENS = False
# If the Google e-mail already belongs to a local account, log in to it and link
# Google. Only e-mails verified by Google match. allauth then removes a password
# set before the e-mail was verified, so whoever registered someone else's
# address can't keep using the account.
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True

GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
GOOGLE_LOGIN_ENABLED = bool(GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET)

# Comma-separated college domains. "klu.ac.in" matches exactly; "*.ac.in"
# matches any subdomain of ac.in. Empty => no Google logins (fails closed).
GOOGLE_ALLOWED_DOMAINS = env_list("GOOGLE_ALLOWED_DOMAINS")

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
        "APPS": (
            [
                {
                    "client_id": GOOGLE_OAUTH_CLIENT_ID,
                    "secret": GOOGLE_OAUTH_CLIENT_SECRET,
                    "key": "",
                }
            ]
            if GOOGLE_LOGIN_ENABLED
            else []
        ),
    }
}

# Domain used by the roster command for generated e-mail addresses.
STUDENT_EMAIL_DOMAIN = os.environ.get("STUDENT_EMAIL_DOMAIN", "college.edu")

# Domains that count as college addresses, for signing up and for verification.
# Same rules as GOOGLE_ALLOWED_DOMAINS.
ALLOWED_COLLEGE_DOMAINS = env_list("ALLOWED_COLLEGE_DOMAINS", "klu.ac.in")

# ---------------------------------------------------------------------------
# E-mail (password reset). Without EMAIL_HOST, messages are printed in the
# terminal running the server instead of being sent.
# ---------------------------------------------------------------------------
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
# False on a live site without a mail server: pages then say so instead of
# promising an e-mail that never arrives.
EMAIL_ENABLED = bool(EMAIL_HOST) or DEBUG or TESTING
EMAIL_PORT = int(os.environ.get("EMAIL_PORT") or 587)
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 10
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = (
    os.environ.get("DEFAULT_FROM_EMAIL") or EMAIL_HOST_USER or "webmaster@localhost"
)

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-in"
TIME_ZONE = os.environ.get("TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static & media files
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))

# Photos go to Vercel Blob when its token is set, otherwise to MEDIA_ROOT.
BLOB_READ_WRITE_TOKEN = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
if ON_VERCEL and not BLOB_READ_WRITE_TOKEN:
    raise ImproperlyConfigured(
        "BLOB_READ_WRITE_TOKEN must be set on Vercel, or photo uploads would fail."
    )

STORAGES = {
    "default": {
        "BACKEND": (
            "store.storage.VercelBlobStorage"
            if BLOB_READ_WRITE_TOKEN and not TESTING
            else "django.core.files.storage.FileSystemStorage"
        )
    },
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if (DEBUG or TESTING)
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

# ---------------------------------------------------------------------------
# Site details (shown in the footer and privacy policy)
# ---------------------------------------------------------------------------
SITE_NAME = "CampusMart"
# The public address, used in shared links and link previews. Never taken from
# the request, which could name another host.
SITE_URL = (
    os.environ.get("SITE_URL", "").strip()
    or os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "")  # set by Vercel
    or "http://localhost:8000"
).rstrip("/")
if "://" not in SITE_URL:
    SITE_URL = f"https://{SITE_URL}"
# Blank hides every e-mail link on the site.
CONTACT_EMAIL = os.environ.get("CAMPUSMART_CONTACT_EMAIL", "").strip()
CAMPUS_ADDRESS = os.environ.get(
    "CAMPUS_ADDRESS", "Student Activity Centre, Main Campus"
)

# Chat: keys that encrypt stored messages (first encrypts, all decrypt).
CHAT_ENCRYPTION_KEYS = env_list("CHAT_ENCRYPTION_KEY")
if not CHAT_ENCRYPTION_KEYS:
    if not (DEBUG or TESTING):
        raise ImproperlyConfigured(
            "CHAT_ENCRYPTION_KEY must be set (see .env.example)."
        )
    # Development only: a key derived from SECRET_KEY.
    CHAT_ENCRYPTION_KEYS = [
        base64.urlsafe_b64encode(
            hashlib.sha256(b"campusmart-chat" + SECRET_KEY.encode()).digest()
        ).decode()
    ]

# Read the visitor's address from the proxy (Vercel or Caddy) on a live site.
TRUST_PROXY_HEADERS = not DEBUG and not TESTING

# Cart
CART_SESSION_KEY = "cart"

# ---------------------------------------------------------------------------
# Production security (enabled automatically when DEBUG is off)
# ---------------------------------------------------------------------------
if not DEBUG and not TESTING:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = env_bool("SECURE_COOKIES", True)
    CSRF_COOKIE_SECURE = env_bool("SECURE_COOKIES", True)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # Caddy already redirects HTTP->HTTPS; enable HSTS once HTTPS is verified.
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "0"))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "WARNING")},
}

# ---------------------------------------------------------------------------
# Test run tweaks: fast password hashing, throwaway media directory.
# ---------------------------------------------------------------------------
if TESTING:
    import tempfile

    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    MEDIA_ROOT = Path(tempfile.mkdtemp(prefix="campusmart-test-media-"))
