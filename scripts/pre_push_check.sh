#!/usr/bin/env bash
# Pre-push sanity check — run before your first git push to GitHub.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

failures=0

fail() {
  echo "FAIL: $1" >&2
  failures=$((failures + 1))
}

pass() {
  echo "OK:   $1"
}

if ! git rev-parse --git-dir >/dev/null 2>&1; then
  fail "Not a git repository. Run: git init"
  exit 1
fi

# Paths that must never be tracked
FORBIDDEN_PATHS=(
  ".env"
  ".venv"
  "venv"
  "results"
  "data/scf/scf_2022.3.json"
  "data/scf"
)

for path in "${FORBIDDEN_PATHS[@]}"; do
  if git ls-files --error-unmatch "$path" >/dev/null 2>&1; then
    fail "Tracked file/dir must be removed from git: $path"
  else
    pass "Not tracked: $path"
  fi
done

# Client RCM / output patterns
while IFS= read -r tracked; do
  base="$(basename "$tracked")"
  case "$base" in
    *.xlsx|*.xls|*.pdf)
      fail "Spreadsheet/output file is tracked (keep client RCMs local): $tracked"
      ;;
    client_*|*_rcm.*|*rcm*.xlsx|*rcm*.csv)
      fail "Possible client RCM is tracked: $tracked"
      ;;
  esac
done < <(git ls-files)

if git ls-files | grep -q '\.env'; then
  fail ".env file is tracked"
else
  pass "No .env files tracked"
fi

# Secret patterns in tracked files (best-effort; skip this script's own patterns)
SECRET_MATCHES=$(git ls-files -z | while IFS= read -r -d '' f; do
  [[ "$f" == "scripts/pre_push_check.sh" ]] && continue
  grep -l -E '(sk-ant-[a-zA-Z0-9_-]{20,}|ghp_[a-zA-Z0-9]{20,}|gho_[a-zA-Z0-9]{20,}|AKIA[0-9A-Z]{16})' "$f" 2>/dev/null || true
done)
if [[ -n "$SECRET_MATCHES" ]]; then
  echo "$SECRET_MATCHES" >&2
  fail "Possible secret token found in tracked files (see above)"
else
  pass "No obvious secret token patterns in tracked files"
fi

echo ""
if [[ "$failures" -gt 0 ]]; then
  echo "$failures check(s) failed. Fix before pushing."
  exit 1
fi

echo "All pre-push checks passed."
echo ""
echo "Before publishing on GitHub, also:"
echo "  - Enable secret scanning: Settings → Code security and analysis"
echo "  - Never commit client control matrices or mapping outputs"
