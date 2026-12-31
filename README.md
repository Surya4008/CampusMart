# CampusMart

A marketplace where verified college students buy and sell new or second-hand
textbooks, gadgets and dorm essentials. Official items come from the
**CampusMart Store**; student listings go through admin moderation before
they appear.

Built with Python 3.13, Django 6, django-allauth 65 (Google OAuth), Bootstrap
5.3 (vendored, no CDN), Pillow, Gunicorn and WhiteNoise.

## Quick start (development)

```bash
./setup.sh                       # venv, install, .env, migrate, collectstatic
source venv/bin/activate
# For local development set DJANGO_DEBUG=true in .env
python manage.py createsuperuser
python manage.py seed_demo       # demo categories, products, Pillow images
python manage.py runserver       # development only
```

Open http://127.0.0.1:8000/ and the admin at http://127.0.0.1:8000/admin/.

## Run the tests

```bash
python manage.py test            # 244 tests
```

## Project layout

| App        | What it does |
|------------|--------------|
| `config/`  | Settings (all from environment variables), root URLs, WSGI |
| `store/`   | Categories, products, storefront pages, search, seller dashboard, public seller pages, seed command |
| `cart/`    | Session-backed cart (no DB tables) and the navbar badge |
| `orders/`  | Checkout (one DB transaction), order history, order admin |
| `chat/`    | Buyer–seller messages, encrypted at rest (`CHAT_ENCRYPTION_KEY`), polled for live updates |
| `accounts/`| Username/password auth, Google domain gate, roster command |
| `templates/`, `static/` | Bootstrap templates, CSS, JS, vendored Bootstrap + Icons |
| `deploy/`  | Caddyfile and systemd unit examples |

## Key URLs

| URL | Page |
|-----|------|
| `/` | Home: hero, category strip, Featured, Latest |
| `/category/<slug>/`, `/product/<slug>/`, `/search/?q=` | Catalog |
| `/cart/`, `/orders/checkout/`, `/orders/`, `/orders/<order number>/` | Buying |
| `/seller/`, `/seller/orders/`, `/seller/products/new/` | Seller dashboard |
| `/seller/<username>/` | Public seller page (route is last, after the fixed `/seller/...` routes) |
| `/auth/login/`, `/auth/register/`, `/auth/logout/` (POST) | Classic auth |
| `/auth/password-reset/` | Forgot password (set `EMAIL_*` in `.env` to send real e-mail) |
| `/accounts/google/login/` | Google sign-in (allauth) |
| `/messages/`, `/messages/with/<username>/` | Inbox and chat |
| `/shop/`, `/about/`, `/services/`, `/contact/`, `/faq/`, `/terms/` | All products and information pages |
| `/privacy/` | Privacy policy (needed for the Google consent screen) |
| `/admin/` | Django Admin control centre |

## Moderation rules

* `seller = None` → official store product, approved automatically.
* Student listings start **Pending**. Admins approve or reject in
  *Admin → Products* (bulk actions or the status field). Rejected listings show
  the `rejected_reason` to the seller.
* Home, category, search, seller pages and the cart only show **approved and
  available** products. Owners (and staff) can preview pending/rejected
  listings with a banner; everyone else gets 404.
* Editing a listing sends it back to Pending.
* Sellers can only edit/delete their own listings (404 otherwise) and cannot
  buy their own items.

## Management commands

```bash
python manage.py seed_demo [--no-students] [--no-images]
python manage.py create_student_accounts roster.csv --domain klu.ac.in \
        --output student_credentials.csv [--reset-existing]
```

The roster is one roll number per line (or the first CSV column; a `roll`
header is skipped). Each student gets `username=<roll>`,
`email=<roll>@<domain>` and a random 14-character password. Re-running skips
existing accounts. The credentials CSV is created with `600` permissions:
hand it out securely and delete it afterwards.

## Configuration (`.env`)

See `.env.example`. Important values:

* `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `ALLOWED_HOSTS`
* `CSRF_TRUSTED_ORIGINS=https://campusmart.example.edu`: required behind
  HTTPS/Caddy, otherwise every form POST returns 403.
* `CAMPUSMART_CONTACT_EMAIL`: public contact address. Blank hides every e-mail link.
* `DB_ENGINE` (`sqlite`, `mysql`, `postgresql`) and `DB_NAME`, `DB_USER`,
  `DB_PASSWORD`, `DB_HOST`, `DB_PORT`. For MariaDB/MySQL install with
  `REQS=requirements-mysql.txt ./setup.sh`; the PostgreSQL driver is in
  `requirements.txt`.
* `DATABASE_URL`: PostgreSQL connection string; replaces the `DB_*` values.
* `BLOB_READ_WRITE_TOKEN`: stores photos in Vercel Blob instead of `MEDIA_ROOT`.
* `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`,
  `GOOGLE_ALLOWED_DOMAINS` (`klu.ac.in`, or `*.ac.in` for any subdomain).
  **Empty means nobody can sign in with Google** (fails closed). The Google
  button only appears once the client ID and secret are set.

## Google OAuth setup (Google Cloud Console)

1. APIs & Services → Credentials → Create OAuth client ID → *Web application*.
2. Authorised redirect URI: `https://<your-domain>/accounts/google/login/callback/`
3. OAuth consent screen: add the privacy policy URL
   `https://<your-domain>/privacy/`, then **publish** the app or add test users.
4. Put the client ID/secret and allowed domains in `.env`, restart Gunicorn.

Usernames for Google users come from the e-mail local part
(`21cs042@klu.ac.in` → `21cs042`, with a number added on clashes). If the e-mail
already belongs to an account, Google is linked to it and any password set before
the e-mail was verified is removed. Unverified Google e-mails are refused, and the domain check runs on every login, so
removing a domain locks out its returning users too.

## Deploying on Vercel

Vercel keeps no files between requests, so the database is hosted PostgreSQL
(Neon) and photos go to Vercel Blob. Without either one the build stops with a
message naming the missing variable.

1. In the Vercel project, open *Storage* and create:
   * a **Neon** database in Singapore. It sets `DATABASE_URL` and
     `DATABASE_URL_UNPOOLED`.
   * a **public Blob** store, with "Add a read-write token env var to this
     connection" ticked. It sets `BLOB_READ_WRITE_TOKEN`.
2. In *Settings → Environment Variables*, tick "Enable access to System
   Environment Variables" and add for Production:

   | Variable | Value |
   |----------|-------|
   | `DJANGO_SECRET_KEY` | a new random key, not the one in `.env` |
   | `CHAT_ENCRYPTION_KEY` | the **same** key as `.env`, or copied messages can't be read |
   | `DJANGO_DEBUG` | `false` |
   | `ALLOWED_HOSTS` | the site's domain, without `https://` |
   | `CSRF_TRUSTED_ORIGINS` | the same domain with `https://` |
   | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_ALLOWED_DOMAINS`, `STUDENT_EMAIL_DOMAIN` | as in `.env` |
   | `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | needed for password-reset e-mail; without them reset links only appear in Vercel's logs |

3. Push to `main`. Production builds run the migrations
   (`deploy/vercel_build.sh`); Vercel runs `collectstatic`.
4. Add `https://<domain>/accounts/google/login/callback/` to the Google client.

To copy the local data once, right after the first deployment and before anyone
uses the live site:

```bash
python manage.py dumpdata --natural-foreign -e contenttypes -e auth.permission \
        -e sessions -e admin.logentry -o campusmart-data.json
DATABASE_URL='<DATABASE_URL_UNPOOLED value>' python manage.py loaddata campusmart-data.json
BLOB_READ_WRITE_TOKEN='<token>' python manage.py copy_media_to_blob
rm campusmart-data.json          # contains e-mail addresses and password hashes
```

Don't put the live `DATABASE_URL` in `.env`: local work would then change the
live site. Uploads are limited to 4 MB; the sell form shrinks larger photos in
the browser, the admin does not.

## Production on your own server

```bash
./setup.sh                                  # install → migrate → collectstatic
gunicorn -c gunicorn.conf.py config.wsgi    # never runserver in production
```

* Use `deploy/campusmart.service.example` (systemd) to keep Gunicorn running.
* Use `deploy/Caddyfile.example`: Caddy handles HTTPS, serves `/media/`, and
  proxies everything else to Gunicorn. WhiteNoise serves compressed, hashed
  static files.
* With `DJANGO_DEBUG=false`, secure cookies and the proxy SSL header are on.
  Set `SECURE_HSTS_SECONDS` once HTTPS works.

## Roadmap

DRF API for a mobile app, Redis for sessions, carts and
Celery, Elasticsearch search, UPI payments, reviews on
completed orders, e-mail notifications, per-college tenancy, and a CDN for images.
