#!/usr/bin/env bash
# Live end-to-end checks against a running server (uvicorn, or the Docker
# image in CI). Requires: server running, curl, jq.
#
# Deliberately NOT an API-semantics suite. Status codes, validation rules and
# business logic are covered by `uv run pytest` (backend/tests/), which is
# faster, isolated, and runs on every PR. What stays here is only what a real
# process and a real HTTP stack can exercise: static file serving, the
# uploads served back off disk, the error responses
# TestClient cannot reproduce. External offline recovery has its own Docker test.
set -euo pipefail

BASE="${BASE:-http://localhost:8000}"
: "${SMOKE_USERNAME:?Set SMOKE_USERNAME to an isolated test administrator}"
: "${SMOKE_PASSWORD:?Set SMOKE_PASSWORD to its password}"
COOKIE_FILE=$(mktemp)
IMAGE_FILE=$(mktemp)
trap 'rm -f "$COOKIE_FILE" "$IMAGE_FILE"' EXIT
LOGIN_BODY=$(python3 -c 'import json, os; print(json.dumps({"username": os.environ["SMOKE_USERNAME"], "password": os.environ["SMOKE_PASSWORD"]}))' |
  command curl -sf -c "$COOKIE_FILE" -H 'content-type: application/json' --data-binary @- "$BASE/api/auth/login")
CSRF_TOKEN=$(echo "$LOGIN_BODY" | jq -er .csrf_token)
curl() { command curl -b "$COOKIE_FILE" -H "X-CSRF-Token: $CSRF_TOKEN" "$@"; }


fail() { echo "FAIL: $*"; exit 1; }

echo "== health =="
curl -sf "$BASE/api/health" | jq .

echo "== anonymous access and cross-origin requests are denied =="
[ "$(command curl -s -o /dev/null -w '%{http_code}' "$BASE/api/products")" = "401" ] || fail "anonymous inventory access allowed"
[ "$(command curl -s -o /dev/null -w '%{http_code}' -X OPTIONS "$BASE/api/products" -H 'Origin: https://example.invalid' -H 'Access-Control-Request-Method: POST')" = "400" ] || fail "untrusted CORS origin allowed"

echo "== uploads: an uploaded photo is actually served back off disk =="
# Smallest possible valid PNG (1x1), decoded from a literal base64 blob so
# this has no dependency on an external fixture file.
PRODUCT=$(curl -sf -X POST "$BASE/api/products" \
  -H 'content-type: application/json' \
  -d '{"name": "Smoke Upload Test"}')
PRODUCT_ID=$(printf '%s' "$PRODUCT" | jq -r .id)
base64 -d > "$IMAGE_FILE" <<'PNG'
iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4ArpMP8aaUSCMAAAAASUVORK5CYII=
PNG
STOCK_BODY=$(printf '%s' "$PRODUCT" | jq '{product_id:.id,product_uuid:.product_uuid,product_revision:.revision,amount:1}')
STOCK=$(curl -sf -X POST "$BASE/api/stock" -H 'content-type: application/json' -d "$STOCK_BODY")
STOCK_ID=$(printf '%s' "$STOCK" | jq -r .id)
BATCH_UUID=$(printf '%s' "$STOCK" | jq -r .batch_uuid)
IMAGE_URL=$(curl -sf -X POST "$BASE/api/stock/$STOCK_ID/photos" -H "X-Vorrat-Batch: $BATCH_UUID" \
  -F "file=@$IMAGE_FILE;type=image/png" | jq -r .url)
case "$IMAGE_URL" in
  /api/batch-photos/*/image) : ;;
  *) fail "expected protected batch image, got $IMAGE_URL" ;;
esac
STATUS=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$IMAGE_URL")
[ "$STATUS" = "200" ] || fail "expected 200 fetching the uploaded image, got $STATUS"

echo "== uploads: independent photos and explicit removal =="
SECOND_IMAGE_URL=$(curl -sf -X POST "$BASE/api/stock/$STOCK_ID/photos" -H "X-Vorrat-Batch: $BATCH_UUID" \
  -F "file=@$IMAGE_FILE;type=image/png" | jq -r .url)
[ "$SECOND_IMAGE_URL" != "$IMAGE_URL" ] || fail "expected a new filename on re-upload"
STATUS=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$IMAGE_URL")
[ "$STATUS" = "200" ] || fail "new upload overwrote existing batch photo"
PHOTO_ID=$(printf '%s' "$IMAGE_URL" | cut -d/ -f4)
curl -sf -X DELETE "$BASE/api/stock/$STOCK_ID/photos/$PHOTO_ID" -H "X-Vorrat-Batch: $BATCH_UUID"
STATUS=$(curl -s -o /dev/null -w '%{http_code}' "$BASE$IMAGE_URL")
[ "$STATUS" = "404" ] || fail "expected 404 for the replaced upload's old path, got $STATUS"
rm -f "$IMAGE_FILE"

echo "== standalone web document =="
curl -sf "$BASE/" | grep -qF '<base href="/">' || fail "missing standalone web document"

echo "== non-finite numbers are rejected over the real HTTP stack (expect 422) (#228) =="
# Kept out of pytest on purpose: the schema rejects these there too, but
# TestClient re-raises the encoder error instead of returning the 422 a real
# server sends, so only a live request exercises what clients actually see.
for payload in \
  '{"product_id": '"$PRODUCT_ID"', "amount": "Infinity"}' \
  '{"product_id": '"$PRODUCT_ID"', "amount": "NaN"}' \
  '{"product_id": '"$PRODUCT_ID"', "amount": 1.5, "price": "-Infinity"}'
do
  payload=$(jq -cn --argjson product "$PRODUCT" --argjson values "$payload" '$values+{product_uuid:$product.product_uuid,product_revision:$product.revision}')
  STATUS=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/api/stock" \
    -H 'content-type: application/json' -d "$payload")
  [ "$STATUS" = "422" ] || fail "expected 422 for non-finite payload $payload, got $STATUS"
done
echo "OK: Infinity/NaN rejected with 422"

echo "== csv export: served as a real download (Content-Disposition) =="
DISPOSITION=$(curl -s -D - -o /dev/null "$BASE/api/stock/export.csv" \
  | tr -d '\r' | awk -F': ' 'tolower($1) == "content-disposition" {print $2}')
case "$DISPOSITION" in
  *stock.csv*) echo "OK: $DISPOSITION" ;;
  *) fail "expected a stock.csv attachment disposition, got '$DISPOSITION'" ;;
esac

echo "== removed backup routes remain denied =="
[ "$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/backup")" = "403" ] || fail "removed backup route reachable"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "$BASE/api/backup/restore")" = "403" ] || fail "removed restore route reachable"
echo "OK"
