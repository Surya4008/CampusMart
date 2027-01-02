#!/usr/bin/env bash
# Copies this computer's accounts, catalog, orders, chats and photos to the live
# site. Run it once, right after the first deployment: it overwrites live rows
# that have the same ID.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=venv/bin/python
umask 077
DATA="$(mktemp -d)/data.json"
trap 'rm -rf "$(dirname "$DATA")"' EXIT  # holds e-mails and password hashes

# ask NAME PREFIX: reads a hidden value into ANSWER, repeating until it fits.
# Hidden values stay off the screen and out of the shell history.
ask() {
  while true; do
    echo
    echo "Paste $1 (starts with $2) and press Enter."
    read -rsp "Nothing will appear while you paste: " ANSWER; echo
    # Accept a copied "psql '...'" command, quotes and stray spaces too.
    ANSWER="$(printf '%s' "$ANSWER" | tr -d "\"' " | sed 's/^psql//')"
    case "$ANSWER" in
      "$2"*) echo "OK, received."; return ;;
      "") echo "Nothing was received. Copy the value again, then paste it." ;;
      *) echo "That isn't the right value. Try again, or press Ctrl+C to stop." ;;
    esac
  done
}

ask DATABASE_URL_UNPOOLED postgres; LIVE_DB="$ANSWER"
ask BLOB_READ_WRITE_TOKEN vercel_blob_rw_; LIVE_BLOB="$ANSWER"

echo
echo "Checking the live site..."
# The live site must be empty apart from accounts made by signing in.
ORDERS_AND_PRODUCTS="$(DATABASE_URL="$LIVE_DB" "$PYTHON" manage.py shell -v 0 -c \
  'from store.models import Product; from orders.models import Order; print(Product.objects.count() + Order.objects.count())')"
if [ "$ORDERS_AND_PRODUCTS" != "0" ]; then
  echo "The live site already has products or orders. Nothing was copied."; exit 1
fi

echo "Copying data..."
DATABASE_URL= "$PYTHON" manage.py dumpdata --natural-foreign -e contenttypes \
  -e auth.permission -e sessions -e admin.logentry -o "$DATA"
DATABASE_URL="$LIVE_DB" "$PYTHON" manage.py loaddata "$DATA"

echo "Copying photos..."
DATABASE_URL= BLOB_READ_WRITE_TOKEN="$LIVE_BLOB" "$PYTHON" manage.py copy_media_to_blob
echo "Done."
