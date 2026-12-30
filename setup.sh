#!/usr/bin/env bash
# CampusMart setup: install -> .env -> migrate -> collectstatic.
# Usage:  ./setup.sh            (SQLite / default requirements)
#         REQS=requirements-mysql.txt ./setup.sh
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"
REQS="${REQS:-requirements.txt}"

if [ ! -d venv ]; then
  echo "==> Creating virtualenv"
  "$PYTHON" -m venv venv
fi
# shellcheck disable=SC1091
source venv/bin/activate

echo "==> Installing dependencies from $REQS"
pip install --upgrade pip >/dev/null
pip install -r "$REQS"

if [ ! -f .env ]; then
  echo "==> Creating .env from .env.example (with fresh keys)"
  KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')"
  CHAT_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
  sed -e "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=${KEY}|" \
      -e "s|^CHAT_ENCRYPTION_KEY=.*|CHAT_ENCRYPTION_KEY=${CHAT_KEY}|" .env.example > .env
  chmod 600 .env
  echo "    Edit .env to set ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, DB_* and Google settings."
fi

echo "==> Applying migrations"
python manage.py migrate --noinput

echo "==> Collecting static files"
python manage.py collectstatic --noinput

echo
echo "Done. Next steps:"
echo "  source venv/bin/activate"
echo "  python manage.py createsuperuser"
echo "  python manage.py seed_demo            # optional demo catalog"
echo "  gunicorn -c gunicorn.conf.py config.wsgi"
