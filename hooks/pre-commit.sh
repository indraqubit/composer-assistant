#!/bin/bash
# Pre-commit checks for a composer-assistant project. Install: see DNA.md, phase 5.
# 1) staged files must not contain the gateway token or a Tailscale hostname (*.ts.net)
# 2) every commit adds a line to _assistant/changelog.md
# 3) revisi.html / laporan.html match revisi.json (revisi.py --check)
# 4) every REAPER save is in the edit journal (jurnal_edit.py --check)
# Bypass only when the composer says so: git commit --no-verify
ROOT="$(git rev-parse --show-toplevel)"
FAIL=0
fail() { echo "pre-commit: $*" >&2; FAIL=1; }

TOKEN="$(cat "$HOME/.iqala-reaper-remote/token" 2>/dev/null)"
while IFS= read -r -d '' f; do
  blob="$(git show ":$f" 2>/dev/null | LC_ALL=C grep -I -n -E '[A-Za-z0-9-]+\.[A-Za-z0-9-]+\.ts\.net' | head -1)"
  [ -n "$blob" ] && fail "Tailscale hostname in $f (line ${blob%%:*})"
  if [ -n "$TOKEN" ] && git show ":$f" 2>/dev/null | LC_ALL=C grep -q -F "$TOKEN"; then fail "gateway token in $f"; fi
done < <(git diff --cached --name-only -z --diff-filter=ACMR)

git diff --cached -U0 -- _assistant/changelog.md | grep -q '^+- ' || fail "no new line in _assistant/changelog.md (format: AGENTS.md > Pencatatan)"
if [ -f "$ROOT/_assistant/revisi.py" ]; then
  out="$(python3 -I "$ROOT/_assistant/revisi.py" --check 2>&1)" || fail "$out"
fi
if [ -f "$ROOT/_assistant/jurnal_edit.py" ]; then
  out="$(python3 -I "$ROOT/_assistant/jurnal_edit.py" --check 2>&1)" || fail "$out"
fi

[ $FAIL -eq 0 ] && echo "pre-commit: checks passed" >&2
exit $FAIL
