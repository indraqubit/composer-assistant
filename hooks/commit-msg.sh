#!/bin/bash
# commit-msg check for a composer-assistant project. First line must start with
#   musik:   music/revision progress; must name "revisi N/T" matching revisi.json
#   harness: tools, rules, docs
#   sync:    state sync, corrections
# Bypass only when the composer says so: git commit --no-verify
MSG="$1"
ROOT="$(git rev-parse --show-toplevel)"
first="$(grep -v '^#' "$MSG" | head -1)"
case "$first" in
  Merge*|Revert*) exit 0 ;;
esac
if ! printf '%s' "$first" | grep -qE '^(musik|harness|sync): .+'; then
  echo "commit-msg: baris pertama harus diawali 'musik: ', 'harness: ' atau 'sync: ' (AGENTS.md)" >&2
  exit 1
fi
if printf '%s' "$first" | grep -q '^musik: '; then
  want="$(python3 -I -c "import json,sys;d=json.load(open(sys.argv[1]));b=d['butir'];print('%d/%d'%(sum(x['status']=='selesai' for x in b),len(b)))" "$ROOT/_assistant/revisi/revisi.json")"
  if ! printf '%s' "$first" | grep -qF "revisi $want"; then
    echo "commit-msg: commit musik harus menyebut 'revisi $want' (dari revisi.json)" >&2
    exit 1
  fi
fi
exit 0
