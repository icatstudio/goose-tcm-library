#!/usr/bin/env bash
# Post-deploy check: every page the live index names must answer as Markdown, with its hero image.
# Usage: tools/live-check.sh [site-url]   (exit 1 on any miss)
set -u
U=${1:-https://icatstudio.github.io/goose-tcm-library}
idx=$(curl -sf "$U/pages/index.json") || { echo "FAIL $U/pages/index.json"; exit 1; }
rc=0
while read -r id image; do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$U/pages/$id.md")
  body=$(curl -sf "$U/pages/$id.md" | head -c 3)
  if [ "$code" != 200 ] || [ "$body" != "---" ]; then echo "FAIL $id.md ($code, starts '$body')"; rc=1; else echo "ok   $id.md"; fi
  if [ -n "$image" ] && [ "$(curl -s -o /dev/null -w '%{http_code}' "$U/pages/$id/$image")" != 200 ]; then echo "FAIL $id/$image"; rc=1; fi
done < <(printf '%s' "$idx" | python3 -c 'import json,sys
for s in json.load(sys.stdin)["sections"]:
    for p in s["pages"]: print(p["id"], p.get("image",""))')
exit $rc
