#!/bin/bash
# run-mcp.sh must find a python3 that has drak_ops, not just the first one on PATH.
#
# A project venv (VS Code's Python activation) puts a python3 without drak_ops first on
# PATH. The wrapper then got an empty helper path, never defined keychain_get, and died
# with a misleading "[FATAL] ... is empty -- Keychain lookup failed" (2026-12-14). It now
# tries each candidate in turn and, when none imports drak_ops, says so.
#
# Hermetic: DRAK_OPS_PYTHONS replaces the candidate list with stubs in a sandbox, the
# stub helper defines keychain_get without calling `security` and replaces `exec`, so no
# server starts. Stub `python3`, `security` and `node` sit first on PATH as backstops.
# No Keychain, no network.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="$ROOT/run-mcp.sh"
PASS=0
FAIL=0

make_sandbox() {
  local dir
  dir="$(mktemp -d)"
  # The stub helper is sourced into the wrapper's own shell, so it can also stand in for
  # `exec`: no wrapper launches a real server, even one named by absolute path.
  cat >"$dir/helper.sh" <<'STUB'
keychain_get() { printf 'stub-value'; }
exec() { echo "SERVER_STARTED"; exit 0; }
STUB
  # Like a venv's python3: no drak_ops.
  cat >"$dir/py-without" <<'STUB'
#!/bin/bash
echo "ModuleNotFoundError: No module named 'drak_ops'" >&2
exit 1
STUB
  # Imports drak_ops: prints the helper path.
  cat >"$dir/py-with" <<STUB
#!/bin/bash
echo "$dir/helper.sh"
STUB
  # Imports drak_ops but names a helper that is not there.
  cat >"$dir/py-stale" <<STUB
#!/bin/bash
echo "$dir/missing-helper.sh"
STUB
  cat >"$dir/node" <<'STUB'
#!/bin/bash
echo "SERVER_STARTED"
STUB
  # Backstops, first on PATH: a wrapper that ignores DRAK_OPS_PYTHONS (an unfixed one)
  # must still reach no real interpreter and no real Keychain.
  cp "$dir/py-without" "$dir/python3"
  cat >"$dir/security" <<'STUB'
#!/bin/bash
exit 44
STUB
  chmod +x "$dir/py-without" "$dir/py-with" "$dir/py-stale" "$dir/node" "$dir/python3" \
    "$dir/security"
  echo "$dir"
}

run_case() {  # $1: candidate list, with SB standing for the sandbox
  local sandbox
  sandbox="$(make_sandbox)"
  OUT="$(DRAK_OPS_PYTHONS="${1//SB/$sandbox}" PATH="$sandbox:$PATH" bash "$SCRIPT" 2>&1 </dev/null)"
  RC=$?
  rm -rf "$sandbox"
}

check() {  # $1: description, $2: 0 when it holds
  if [ "$2" -eq 0 ]; then
    echo "  ok: $1"; PASS=$((PASS+1))
  else
    echo "  FAIL: $1"; sed 's/^/       /' <<<"$OUT"; FAIL=$((FAIL+1))
  fi
}

has() { grep -qF -- "$1" <<<"$OUT"; }

echo "case: first python3 lacks drak_ops, a later one has it -> lookup works"
run_case "SB/py-without SB/py-with"
has "drak_ops helper import failed"; check "no import-failed error" $((! $?))
has "Keychain lookup failed"; check "no Keychain-lookup error" $((! $?))
has "SERVER_STARTED" || has "dist/index.js missing"
check "got past the credential checks" $?

echo "case: a helper path that is not there is skipped"
run_case "SB/py-stale SB/py-with"
has "drak_ops helper import failed"; check "no import-failed error" $((! $?))
has "Keychain lookup failed"; check "no Keychain-lookup error" $((! $?))

echo "case: no candidate has drak_ops -> says so, exits 1, starts nothing"
run_case "SB/py-without SB/no-such-python"
has "drak_ops helper import failed"; check "names the import failure" $?
has "Keychain lookup failed"; check "no misleading Keychain-lookup error" $((! $?))
has "SERVER_STARTED"; check "server not started" $((! $?))
[ "$RC" -eq 1 ]; check "exit 1 (got $RC)" $?

echo
echo "passed=$PASS failed=$FAIL"
[ "$FAIL" -eq 0 ]
