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

# Typed values stay hidden and out of the shell history.
read -rsp "Paste DATABASE_URL_UNPOOLED, then press Enter: " LIVE_DB; echo
read -rsp "Paste BLOB_READ_WRITE_TOKEN, then press Enter: " LIVE_BLOB; echo
case "$LIVE_DB" in
  postgres://*|postgresql://*) ;;
  *) echo "The first value must start with postgresql://. Nothing was copied."; exit 1 ;;
esac
case "$LIVE_BLOB" in
  vercel_blob_rw_*) ;;
  *) echo "The second value must start with vercel_blob_rw_. Nothing was copied."; exit 1 ;;
esac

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
