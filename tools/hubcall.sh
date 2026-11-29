#!/usr/bin/env bash
# One budgeted, anonymous, metadata-only Hub API call.
# Usage: tools/hubcall.sh <label> <url>
# Writes data/calls/<n>-<label>.{headers,body.json} and appends one line to data/calls/ledger.tsv.
set -euo pipefail

SESSION_BUDGET=${SESSION_BUDGET:-8}
UA='hub-signal-integrity-study/0.1 (research; contact pending)'
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DIR="$ROOT/data/calls"
LEDGER="$DIR/ledger.tsv"
mkdir -p "$DIR"

label=$1 url=$2

# Only list and detail metadata endpoints; never files, resolvers, trees, or liker lists.
allow='^https://huggingface\.co/api/(models|datasets|spaces)(/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)?(\?[^/]*)?$'
if [[ ! $url =~ $allow ]] || [[ $url == *resolve* ]]; then
  echo "REFUSED: not a list/detail metadata URL: $url" >&2; exit 2
fi

if [[ -f $LEDGER ]] && grep -q $'\t429\t' "$LEDGER"; then
  echo "REFUSED: a previous call got 429; stop calling." >&2; exit 3
fi

used=$( [[ -f $LEDGER ]] && wc -l <"$LEDGER" || echo 0 )
if (( used >= SESSION_BUDGET )); then
  echo "REFUSED: budget exhausted ($used/$SESSION_BUDGET)" >&2; exit 4
fi

n=$((used + 1))
base="$DIR/$(printf '%02d' "$n")-$label"
ts=$(date -u +%FT%TZ)
status=$(curl -sS -g -A "$UA" -H 'Accept: application/json' \
  -D "$base.headers" -o "$base.body.json" -w '%{http_code}' "$url")

hdr() { grep -i "^$1:" "$base.headers" | head -1 | cut -d' ' -f2- | tr -d '\r' || true; }
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$n" "$ts" "$status" "$(hdr ratelimit)" "$(hdr ratelimit-policy)" "$(hdr link)" "$url" >>"$LEDGER"

echo "call $n/$SESSION_BUDGET  $ts  HTTP $status"
echo "  RateLimit: $(hdr ratelimit)"
echo "  RateLimit-Policy: $(hdr ratelimit-policy)"
echo "  Link: $(hdr link)"
[[ $status == 429 ]] && { echo "  Retry-After: $(hdr retry-after). STOPPING." >&2; exit 5; }
exit 0
