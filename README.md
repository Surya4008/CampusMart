# CampusMart

A marketplace where verified college students buy and sell new or second-hand
books, gadgets and dorm essentials. Official items come from the
**CampusMart Store**; student listings go through admin moderation before
they appear.

Built with Python 3.13, Django 6, django-allauth 65 (Google OAuth), Bootstrap
5.3 (vendored), the Inter font (Google Fonts), Pillow, Gunicorn and WhiteNoise.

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
python manage.py test            # 409 tests
```

## Project layout

| App        | What it does |
|------------|--------------|
| `config/`  | Settings (all from environment variables), root URLs, WSGI |
| `store/`   | Categories, products, storefront pages, search, seller dashboard, public seller pages, seed command |
| `cart/`    | Session-backed cart (no DB tables) and the navbar badge |
| `orders/`  | Checkout (one DB transaction), order history, order admin |
| `chat/`    | Buyer–seller messages, encrypted at rest (`CHAT_ENCRYPTION_KEY`), in a floating panel or at `/messages/`, polled for live updates |
| `accounts/`| Email login, Google sign-in, college verification, login limits, roster command |
| `templates/`, `static/` | Bootstrap templates, CSS, JS, vendored Bootstrap + Icons. Fonts, sizes, shadows and spacing are variables at the top of `static/css/campusmart.css` |
| `deploy/`  | Caddyfile and systemd unit examples |

## Key URLs

| URL | Page |
|-----|------|
| `/` | Home: hero, category strip, Featured, Latest |
| `/category/<slug>/`, `/product/<slug>/`, `/search/?q=` | Catalog |
| `/cart/`, `/orders/checkout/`, `/orders/`, `/orders/<order number>/` | Buying |
| `/seller/`, `/seller/orders/`, `/seller/products/new/` | Seller dashboard |
| `/seller/u/<id>/` | Public seller page |
| `/auth/login/`, `/auth/register/`, `/auth/logout/` (POST) | Email and password accounts |
| `/auth/verify/` | Verify a college email |
| `/auth/password-reset/` | Forgot password (set `EMAIL_*` in `.env` to send real e-mail) |
| `/accounts/google/login/` | Google sign-in (allauth) |
| `/messages/`, `/messages/u/<id>/` | Inbox and chat |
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
* A listing has 1 to 5 photos (`ProductImage`); the first is the cover, and
  `Product.image` is a copy of it. Every upload becomes a 1000×1000 JPEG without
  EXIF or GPS data (`store/photos.py`).
* A category's `selling_rule` is shown on the sell form and on the product page in
  the admin. Medicines are never allowed.
* Students report listings from the product page; see *Admin → Reports*.
* `actual_price` is the original price, `price` the selling price. Products more
  than 90% off are marked in the admin (filter *price check*).
* Categories have one level of subcategories (`parent`). A parent's page and
  counts include them. The Categories menu lists only categories with live products.
* Students can like products; only the number of likes is public.
* Category icons are the SVG files in `static/img/categories/`, chosen in the
  admin. To add one, save the file there and add its name to `CATEGORY_ICONS` in
  `store/models.py`.
* Sellers can only edit/delete their own listings (404 otherwise) and cannot
  buy their own items.

## Management commands

```bash
python manage.py seed_demo [--no-students] [--no-images]
python manage.py create_student_accounts roster.csv --domain klu.ac.in \
        --output student_credentials.csv [--reset-existing]
```

The roster is one roll number per line (or the first CSV column; a `roll`
header is skipped). Each student gets
`email=<roll>@<domain>`, which is also their login, and a random 14-character password. Re-running skips
existing accounts. The credentials CSV is created with `600` permissions:
hand it out securely and delete it afterwards.

## Configuration (`.env`)

See `.env.example`. Important values:

* `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `ALLOWED_HOSTS`
* `CSRF_TRUSTED_ORIGINS=https://campusmart.example.edu`: required behind
  HTTPS/Caddy, otherwise every form POST returns 403.
* `SITE_URL`: the public address, e.g. `https://campusmart-india.vercel.app`, used in
  shared links and link previews.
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
* `ALLOWED_COLLEGE_DOMAINS`: college addresses accepted for sign-up and
  verification (default `klu.ac.in`).

## Google OAuth setup (Google Cloud Console)

1. APIs & Services → Credentials → Create OAuth client ID → *Web application*.
2. Authorised redirect URI: `https://<your-domain>/accounts/google/login/callback/`
3. OAuth consent screen: add the privacy policy URL
   `https://<your-domain>/privacy/`, then **publish** the app or add test users.
4. Put the client ID/secret and allowed domains in `.env`, restart Gunicorn.

If a Google e-mail belongs to an existing account, Google is linked to it.
Passwords are kept, except on an account that signed up with a password and never
confirmed the address: someone else may have made it. Unverified Google e-mails
are refused, and the domain check runs on every login, so removing a domain
locks out its returning users too.

## Accounts

* People log in with their email. Usernames are random, internal and never
  shown; others see "Priya S.". Staff can still use their username at `/admin/`.
* Sign-up needs an address in `ALLOWED_COLLEGE_DOMAINS` (default `klu.ac.in`).
* Until a college email is verified, by link or Google, an account can't sell,
  chat or check out. Staff are exempt. An admin can verify someone by filling in
  the student profile on the user's admin page.
* Logins stop for 10 minutes after 5 failures for an email, or 50 from one IP
  address (a campus network may share one). Limits are in `accounts/throttle.py`.
  The `/admin/` login page has no such limit.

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
   | `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | needed for verification links, password resets and chat alerts; without them students can only verify with Google |

3. Push to `main`. Production builds run the migrations
   (`deploy/vercel_build.sh`); Vercel runs `collectstatic`.
4. Add `https://<domain>/accounts/google/login/callback/` to the Google client.

To copy the local data once, right after the first deployment and before anyone
uses the live site:

```bash
bash deploy/copy_data_to_live.sh   # asks for DATABASE_URL_UNPOOLED and BLOB_READ_WRITE_TOKEN
```

Don't put the live `DATABASE_URL` in `.env`: local work would then change the
live site. An upload is limited to 4 MB in total; the sell form shrinks photos in
the browser first, the admin does not, so add large photos there one at a time.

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
