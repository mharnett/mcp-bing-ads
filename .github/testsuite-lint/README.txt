Vendored, byte for byte, from mharnett/quality-control at cbfc702
(testsuite_lint.py, testsuite_lint_js.mjs). Do not edit here: change the lint
in quality-control, then copy both files back and update the commit above.

  sha256 36f294d1e06b309b0086a41c46ac6e47cb199a0e7c21c6a0fe2570e807842b5c  testsuite_lint.py
  sha256 753db5aebf69d870be1f8f9255c69be6372a9317d012ddb4c0aa9144591ff3f0  testsuite_lint_js.mjs

Why a copy: quality-control is private and this repo's CI holds no token that
could check it out.

The test-lint job in .github/workflows/test.yml runs it in diff mode: the
JS/TS files a pull request (or a push to main) changes may not gain a test that
cannot fail (no assertion, expect(true), an expect swallowed by a catch).
Offences already in a file are not reported; quality-control's
testsuite_lint_allowlists/ lists them for the Claude Code Stop hook.
