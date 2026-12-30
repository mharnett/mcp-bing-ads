"""Test-offence ratchet: tests that cannot fail, gated by a list that only shrinks.

Triage ledger 2026-11-14, part (1). The 2026-11-14 review of every repo's
tests found the same few shapes of test that cannot fail. This lint finds the
ones an AST check gets right, and nothing else:

  no-assert            a test with no assertion: no `assert`, no `raise`, no
                       assert*/fail/raises/warns call, and no call to a helper
                       in the same file that has one.
  assert-always-true   `assert True`, `assert x or True`, `assert (x, "msg")`,
                       `self.assertTrue(1)`: an assertion that holds whatever x is.
  assert-swallowed     an assertion inside `try:` whose broad handler (bare,
                       Exception, BaseException, AssertionError) neither
                       re-raises nor asserts, or inside
                       `contextlib.suppress(<broad>)` or `pytest.raises(<broad>)`.
  returns-value        a test that returns a value: pytest ignores it (with a
                       PytestReturnNotNoneWarning), so `return False` passes.
  no-module-import     test_<name>.py, where this repo has a module <name>, that
                       never imports or otherwise reaches it (import, patch
                       target, path string, fixture argument).
  hardcoded-user-path  a string in code (not a docstring or comment) holding
                       the home directory of one machine, /Users/mark.

Unfrozen clocks, prose reads and mock-heavy tests stay out: they are regex
over whole files, and reviewers found them noisy.

JS/TS test files (vitest, jest, node:test: `*.test.ts`, `*.spec.mjs`, ..., and
any module that imports a test framework, like mcp-test-harness's suites) go to
testsuite_lint_js.mjs, which parses them with the TypeScript compiler API and
reports three of the same kinds: no-assert (an it()/test() with no expect*/
assert*/fail call, throw or asserting same-file helper), assert-always-true
(expect(true).toBe(true), assert.ok(x || true)) and assert-swallowed (an
expectation in a try whose catch neither rethrows nor asserts, or every
expectation in a catch or .catch() callback with no expect.assertions guard).
Their keys read `<path>::<describe> > <test name>  <kind>`. They need node and
the typescript package (the scanned repo's, else this repo's devDependency);
without them the lint exits 2, never a silent pass.

The gate is an allowlist of today's offences, `testsuite_lint_allowlist.txt`,
one `<path>::<test>  <kind>` per line, keyed on the test's name, never a line
number (catchall_lint.py's lesson). Same shape as the Keychain ratchet
(tests/test_keychain_lookups_use_drak_ops.py) and git's candidate set
(tracked files plus untracked ones git would add):

  * an offence not on the list fails, so a bad test cannot be swapped in for
    one removed, as it can under a count baseline;
  * a listed test that still exists and no longer offends fails until its line
    goes, so a fixed test cannot regress unseen;
  * a listed test that no longer exists is ignored: deleting tests costs no
    edit (`--prune` drops such lines whenever convenient);
  * with `--base REF` (CI passes HEAD^1), any line the base commit's list lacks
    fails: the list may only shrink. The one exception is a DETECTOR_VERSION
    bump, which grandfathers what a new or changed detector finds.

A repo with no CI and no allowlist gets the same detectors from the
test-coverage-check.sh Stop hook, in diff mode: only offences a change adds to
the test files it touches.

Usage:
    python testsuite_lint.py                     # check the whole repo
    python testsuite_lint.py --base HEAD^1       # ... and that the list did not grow
    python testsuite_lint.py --files a.py b.py   # check only these test files
    python testsuite_lint.py --prune             # drop fixed and deleted tests' lines
    python testsuite_lint.py --init              # write the first list (refuses to overwrite)
    python testsuite_lint.py --diff-base HEAD --files tests/test_x.py   # no allowlist
    python testsuite_lint.py --root ../mcp-x --allowlist $PWD/testsuite_lint_allowlists/mcp-x.txt \
        --files src/a.test.ts                    # another repo, against its list here
    python testsuite_lint.py --base HEAD^1 --shrink-only testsuite_lint_allowlists/*.txt

testsuite_lint_allowlists/<repo>.txt holds the shrink-only list of a repo
whose CI does not run this lint (the TS MCP servers), named after its GitHub
repo. The test-coverage-check.sh hook checks the JS/TS test files a session
touches there against it; this repo's CI checks the lists may only shrink.

Stdlib only, so another repo's hook can run it with any python3.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Iterable, Optional

#: Bump when a detector changes what it finds; the bump is what lets the
#: allowlist grow (see growth()).
DETECTOR_VERSION = 1

KINDS = (
    "no-assert",
    "assert-always-true",
    "assert-swallowed",
    "returns-value",
    "no-module-import",
    "hardcoded-user-path",
)

DEFAULT_ALLOWLIST = "testsuite_lint_allowlist.txt"
REPO_ALLOWLIST_DIR = "testsuite_lint_allowlists"

#: Scope of an offence that belongs to the file, not to one test.
MODULE_SCOPE = "<module>"

#: Directories that hold someone else's code or another checkout. `_canonical`
#: is CI's checkout of drak-automation-shared inside this workspace
#: (build-check.yml); `.claude` holds agent worktrees.
SKIP_DIRS = frozenset({
    ".git", ".claude", "_canonical", "node_modules", "site-packages",
    "dist-packages", ".venv", "venv", "__pycache__",
})

#: JS/TS: the files vitest, jest and node:test collect by default, and the
#: extensions a module that imports a test framework may have. Build output
#: (`dist/`, committed in some repos) holds compiled copies of the tests.
_JS_EXT_RE = re.compile(r"(?<!\.d)\.(?:c|m)?[jt]sx?$")
_JS_TEST_RE = re.compile(r"\.(?:test|spec)\.(?:c|m)?[jt]sx?$")
_JS_PATHSPECS = ("*.js", "*.mjs", "*.cjs", "*.jsx", "*.ts", "*.mts", "*.cts", "*.tsx")
_JS_SKIP_DIRS = frozenset({"dist"})
_JS_FRAMEWORK_RE = re.compile(
    r"""(?:\bfrom\s*|\brequire\s*\(\s*|\bimport\s*\(\s*)["'](?:vitest|node:test|@jest/globals)["']""")
JS_HELPER = Path(__file__).resolve().with_name("testsuite_lint_js.mjs")


class JsLintUnavailable(RuntimeError):
    """node or the typescript package is missing: the JS/TS half cannot run."""


# Assembled so the module never holds the literal it looks for.
_USER_HOME = "/Users/" + "mark"
_USER_PATH_RE = re.compile(re.escape(_USER_HOME) + r"(?![\w.-])")

_BROAD = frozenset({"Exception", "BaseException", "AssertionError"})
_ASSERT_CALL_NAMES = frozenset({"fail", "raises", "warns", "deprecated_call"})
_GIT_LOCATION_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                      "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR")
_HEADER = (
    "# testsuite_lint allowlist: test offences that predate the gate.\n"
    "# Delete a line when you fix its test. Never add one: CI compares this file\n"
    "# with the base commit's and fails if it grew. Deleted tests' lines are\n"
    "# ignored; `python testsuite_lint.py --prune` drops them.\n"
)
_VERSION_RE = re.compile(r"^#\s*detectors:\s*(\d+)\s*$")


@dataclass(frozen=True)
class Offence:
    path: str
    scope: str
    kind: str
    line: int = field(default=0, compare=False)

    @property
    def key(self) -> str:
        return f"{self.path}::{self.scope}  {self.kind}"


@dataclass
class FileResult:
    offences: list[Offence]
    tests: set[str]


@dataclass
class ScanResult:
    offences: list[Offence]
    tests: set[tuple[str, str]]  # (path, scope) for every test pytest would collect
    files: set[str]              # every test file scanned


@dataclass
class Verdict:
    new: list[Offence]
    fixed: list[str]
    stale: list[str]


# ---------------------------------------------------------------------------
# Which files and functions are tests (pytest's default collection rules).
# ---------------------------------------------------------------------------

def is_js(rel_path: str) -> bool:
    return bool(_JS_EXT_RE.search(PurePosixPath(rel_path).name))


def is_test_file(rel_path: str) -> bool:
    name = PurePosixPath(rel_path).name
    if is_js(rel_path):
        return bool(_JS_TEST_RE.search(name))
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def defines_js_tests(text: str) -> bool:
    """A JS/TS module that imports a test framework defines tests whatever its
    name (mcp-test-harness's src/suites/*.ts, which every MCP server runs)."""
    return bool(_JS_FRAMEWORK_RE.search(text))


def named_module(rel_path: str) -> str:
    """The module a test file's name claims: test_foo.py and foo_test.py -> foo."""
    stem = PurePosixPath(rel_path).stem
    if stem.startswith("test_"):
        return stem[len("test_"):]
    if stem.endswith("_test"):
        return stem[: -len("_test")]
    return stem


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = _dotted(node.value)
        return f"{inner}.{node.attr}" if inner else node.attr
    return ""


def _callee(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _sets_test_false(body: list[ast.stmt]) -> bool:
    for stmt in body:
        if isinstance(stmt, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "__test__" for t in stmt.targets):
            return isinstance(stmt.value, ast.Constant) and not stmt.value.value
    return False


def _is_fixture(fn: ast.AST) -> bool:
    for dec in getattr(fn, "decorator_list", []):
        target = dec.func if isinstance(dec, ast.Call) else dec
        if _dotted(target).split(".")[-1] == "fixture":
            return True
    return False


def _is_test_class(cls: ast.ClassDef) -> bool:
    is_testcase = any(_dotted(b).split(".")[-1].endswith("TestCase") for b in cls.bases)
    if not (cls.name.startswith("Test") or is_testcase):
        return False
    if _sets_test_false(cls.body):
        return False
    if not is_testcase and any(
            isinstance(s, ast.FunctionDef) and s.name == "__init__" for s in cls.body):
        return False
    return True


def _test_functions(tree: ast.Module):
    """(qualname, node) for every test pytest collects from this module."""
    if _sets_test_false(tree.body):
        return

    def walk_class(cls: ast.ClassDef, prefix: str):
        for stmt in cls.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if stmt.name.startswith("test") and not _is_fixture(stmt):
                    yield f"{prefix}{cls.name}::{stmt.name}", stmt
            elif isinstance(stmt, ast.ClassDef) and _is_test_class(stmt):
                yield from walk_class(stmt, f"{prefix}{cls.name}::")

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name.startswith("test") and not _is_fixture(stmt):
                yield stmt.name, stmt
        elif isinstance(stmt, ast.ClassDef) and _is_test_class(stmt):
            yield from walk_class(stmt, "")


# ---------------------------------------------------------------------------
# Detectors.
# ---------------------------------------------------------------------------

def _is_assert_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    name = _callee(node)
    return name.startswith(("assert", "_assert")) or name in _ASSERT_CALL_NAMES


def _asserting_helpers(tree: ast.Module) -> set[str]:
    """Names of functions in this file that assert, directly or through each other."""
    defs: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defs.setdefault(node.name, []).append(node)
    asserting: set[str] = set()
    changed = True
    while changed:
        changed = False
        for name, nodes in defs.items():
            if name in asserting:
                continue
            if any(_asserts(n, asserting) for n in nodes):
                asserting.add(name)
                changed = True
    return asserting


def _asserts(fn: ast.AST, helpers: set[str]) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, (ast.Assert, ast.Raise)) or _is_assert_call(node):
            return True
        if isinstance(node, ast.Call) and _callee(node) in helpers:
            return True
    return False


def _always_true(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return bool(node.value)
    if isinstance(node, ast.Tuple):
        return bool(node.elts)
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.Or):
            return any(_always_true(v) for v in node.values)
        return all(_always_true(v) for v in node.values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return isinstance(node.operand, ast.Constant) and not node.operand.value
    return False


def _has_always_true(fn: ast.AST) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert) and _always_true(node.test):
            return True
        if (isinstance(node, ast.Call) and _callee(node) == "assertTrue"
                and node.args and _always_true(node.args[0])):
            return True
    return False


def _names_broad(node: Optional[ast.AST]) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Tuple):
        return any(_names_broad(e) for e in node.elts)
    return _dotted(node).split(".")[-1] in _BROAD


def _resurfaces(body: list[ast.stmt]) -> bool:
    for stmt in body:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.Raise, ast.Assert)) or _is_assert_call(node):
                return True
    return False


def _contains_assertion(stmts: list[ast.stmt]) -> bool:
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Assert) or _is_assert_call(node):
                return True
    return False


def _broad_context(item: ast.withitem) -> bool:
    call = item.context_expr
    if not isinstance(call, ast.Call) or _callee(call) not in ("suppress", "raises"):
        return False
    return any(_names_broad(a) for a in call.args[:1] if _callee(call) == "raises") or (
        _callee(call) == "suppress" and any(_names_broad(a) for a in call.args))


def _has_swallowed_assert(fn: ast.AST) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, (ast.Try, getattr(ast, "TryStar", ast.Try))):
            swallowing = [h for h in node.handlers
                          if _names_broad(h.type) and not _resurfaces(h.body)]
            if swallowing and _contains_assertion(node.body):
                return True
        if isinstance(node, (ast.With, ast.AsyncWith)):
            if any(_broad_context(i) for i in node.items) and _contains_assertion(node.body):
                return True
    return False


def _own_nodes(fn: ast.AST):
    """Nodes of `fn`'s own body, not of functions, lambdas or classes it defines."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(node))


def _returns_value(fn: ast.AST) -> bool:
    for node in _own_nodes(fn):
        if isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            return True
    return False


def _docstring_nodes(tree: ast.Module) -> set[int]:
    """ids of string constants that are prose: docstrings and bare string statements."""
    prose: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        for stmt in body if isinstance(body, list) else []:
            if (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, str)):
                prose.add(id(stmt.value))
    return prose


_REF_RE = re.compile(r"^[\w./-]+$")


def _reaches_module(tree: ast.Module, stem: str, prose: set[int]) -> bool:
    def has_component(dotted: str) -> bool:
        return stem in re.split(r"[./]", dotted)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(has_component(a.name) for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module and has_component(node.module):
                return True
            if any(a.name == stem for a in node.names):
                return True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in prose and _REF_RE.match(node.value) and has_component(node.value):
                return True
        elif isinstance(node, ast.arg) and node.arg == stem:
            return True
        elif isinstance(node, ast.Name) and node.id == stem:
            return True
    return False


def _user_path_scopes(tree: ast.Module, tests: dict[int, str], prose: set[int]) -> list[tuple[str, int]]:
    """(scope, line) of every code string holding the user path."""
    owner: dict[int, str] = {}
    for fn_id, qual in tests.items():
        owner[fn_id] = qual
    found: list[tuple[str, int]] = []

    def visit(node: ast.AST, scope: str):
        if id(node) in owner:
            scope = owner[id(node)]
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and id(node) not in prose and _USER_PATH_RE.search(node.value)):
            found.append((scope, node.lineno))
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, MODULE_SCOPE)
    return found


def _node() -> str:
    node = os.environ.get("TESTSUITE_LINT_NODE") or shutil.which("node")
    if not node:
        raise JsLintUnavailable("node is not on PATH; the JS/TS test lint needs it")
    return node


def find_js_offences(sources: dict[str, str], root: Optional[Path | str] = None) -> dict[str, FileResult]:
    """Run testsuite_lint_js.mjs once over JS/TS sources keyed by repo path.

    `root` is where typescript is looked for first (the scanned repo); this
    repo's own node_modules is the fallback. Raises JsLintUnavailable when node
    or typescript is missing or the helper fails: never an empty result.
    """
    if not sources:
        return {}
    payload = json.dumps([{"path": p, "source": s} for p, s in sources.items()])
    try:
        proc = subprocess.run(
            [_node(), str(JS_HELPER), "--root", str(root or JS_HELPER.parent)],
            input=payload, capture_output=True, text=True,
        )
    except OSError as exc:
        raise JsLintUnavailable(f"could not run node: {exc}") from exc
    if proc.returncode != 0:
        raise JsLintUnavailable(f"{JS_HELPER.name} exited {proc.returncode}: {proc.stderr.strip()}")
    out: dict[str, FileResult] = {}
    for item in json.loads(proc.stdout):
        rel = item["path"]
        offences = [Offence(path=rel, scope=o["scope"], kind=o["kind"], line=o["line"])
                    for o in item["offences"]]
        offences.sort(key=lambda o: (o.path, o.scope, KINDS.index(o.kind)))
        out[rel] = FileResult(offences=offences, tests=set(item["tests"]))
    missing = set(sources) - set(out)
    if missing:
        raise JsLintUnavailable(f"{JS_HELPER.name} returned nothing for {sorted(missing)}")
    return out


def find_offences(source: str, rel_path: str, module_stems: frozenset[str]) -> FileResult:
    """Every offence in one test file's source, and the tests it holds.

    `rel_path` is the file's path in its repo (it decides the module the file
    names, and whether it is JS/TS); `module_stems` is the set of module names
    that repo has.
    """
    if is_js(rel_path):
        return find_js_offences({rel_path: source})[rel_path]
    tree = ast.parse(source)
    prose = _docstring_nodes(tree)
    helpers = _asserting_helpers(tree)
    offences: list[Offence] = []
    tests: dict[int, str] = {}

    def add(scope: str, kind: str, line: int):
        offences.append(Offence(path=rel_path, scope=scope, kind=kind, line=line))

    for qual, fn in _test_functions(tree):
        tests[id(fn)] = qual
        if not _asserts(fn, helpers):
            add(qual, "no-assert", fn.lineno)
        if _has_always_true(fn):
            add(qual, "assert-always-true", fn.lineno)
        if _has_swallowed_assert(fn):
            add(qual, "assert-swallowed", fn.lineno)
        if _returns_value(fn):
            add(qual, "returns-value", fn.lineno)

    if tests or not _sets_test_false(tree.body):
        stem = named_module(rel_path)
        if stem in module_stems and not _reaches_module(tree, stem, prose):
            add(MODULE_SCOPE, "no-module-import", 1)

    if _sets_test_false(tree.body):
        return FileResult(offences=[], tests=set())

    seen: set[str] = set()
    for scope, line in _user_path_scopes(tree, tests, prose):
        if scope not in seen:
            seen.add(scope)
            add(scope, "hardcoded-user-path", line)

    offences.sort(key=lambda o: (o.path, o.scope, KINDS.index(o.kind)))
    return FileResult(offences=offences, tests=set(tests.values()))


# ---------------------------------------------------------------------------
# The repo scan.
# ---------------------------------------------------------------------------

def _git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in _GIT_LOCATION_VARS}


def candidate_files(root: Path) -> list[str]:
    """Every .py and JS/TS file git tracks or would add under `root`, minus
    SKIP_DIRS (and, for JS/TS, build output)."""
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
         "--exclude-standard", "--", "*.py", *_JS_PATHSPECS],
        capture_output=True, text=True, env=_git_env(),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git ls-files failed under {root}: {proc.stderr.strip()}")
    out = []
    for rel in sorted(set(proc.stdout.split("\0"))):
        dirs = PurePosixPath(rel).parts[:-1]
        if not rel or SKIP_DIRS.intersection(dirs):
            continue
        if is_js(rel) and _JS_SKIP_DIRS.intersection(dirs):
            continue
        if not rel.endswith(".py") and not is_js(rel):
            continue
        if (root / rel).is_file():
            out.append(rel)
    return out


def module_stems(paths: Iterable[str]) -> frozenset[str]:
    """Module names a repo defines: non-test .py files and package directories."""
    stems: set[str] = set()
    for rel in paths:
        p = PurePosixPath(rel)
        if not rel.endswith(".py") or is_test_file(rel) or p.name == "conftest.py":
            continue
        if p.name == "__init__.py":
            if len(p.parts) > 1:
                stems.add(p.parts[-2])
        else:
            stems.add(p.stem)
    return frozenset(stems)


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(errors="replace")


def test_files(root: Path, candidates: Iterable[str]) -> list[str]:
    """The candidates that hold tests: test-named files, and JS/TS modules
    that import a test framework."""
    return [f for f in candidates
            if is_test_file(f) or (is_js(f) and defines_js_tests(_read(root, f)))]


def scan(root: Path | str, files: Optional[Iterable[str]] = None) -> ScanResult:
    root = Path(root)
    candidates = candidate_files(root)
    stems = module_stems(candidates)
    if files is not None:
        limit = {PurePosixPath(f).as_posix() for f in files}
        candidates = [f for f in candidates if f in limit]
    wanted = test_files(root, candidates)
    offences: list[Offence] = []
    tests: set[tuple[str, str]] = set()
    results: dict[str, FileResult] = find_js_offences(
        {rel: _read(root, rel) for rel in wanted if is_js(rel)}, root)
    for rel in wanted:
        if is_js(rel):
            continue
        try:
            results[rel] = find_offences(_read(root, rel), rel, stems)
        except SyntaxError:
            continue  # a file that does not parse fails at collection already
    for rel in wanted:
        if rel in results:
            offences.extend(results[rel].offences)
            tests.update((rel, t) for t in results[rel].tests)
    return ScanResult(offences=offences, tests=tests, files=set(wanted))


# ---------------------------------------------------------------------------
# The allowlist.
# ---------------------------------------------------------------------------

def _split_key(key: str) -> tuple[str, str]:
    path_scope, _, _ = key.partition("  ")
    path, _, scope = path_scope.partition("::")
    return path, scope


def parse_allowlist(text: str) -> tuple[int, set[str]]:
    version: Optional[int] = None
    entries: set[str] = set()
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            m = _VERSION_RE.match(line)
            if m:
                version = int(m.group(1))
            continue
        # The kind is the last word; JS/TS test names before it hold spaces.
        parts = line.rsplit(None, 1)
        if len(parts) != 2 or "::" not in parts[0] or parts[1] not in KINDS:
            raise ValueError(f"allowlist line {n} is not `<path>::<test>  <kind>`: {raw!r}")
        path, _, scope = parts[0].partition("::")
        if not path or not scope.strip():
            raise ValueError(f"allowlist line {n} has an empty path or test: {raw!r}")
        entries.add(f"{parts[0].rstrip()}  {parts[1]}")
    if version is None:
        raise ValueError("allowlist has no `# detectors: N` line")
    return version, entries


def format_allowlist(entries: Iterable[str], version: int = DETECTOR_VERSION) -> str:
    return _HEADER + f"# detectors: {version}\n" + "".join(f"{e}\n" for e in sorted(entries))


def check(result: ScanResult, allowed: set[str],
          only_files: Optional[set[str]] = None) -> Verdict:
    in_scope = (lambda path: path in only_files) if only_files is not None else (lambda path: True)
    found = {o.key for o in result.offences}
    new = [o for o in result.offences if o.key not in allowed and in_scope(o.path)]
    fixed, stale = [], []
    for key in sorted(allowed - found):
        path, scope = _split_key(key)
        if not in_scope(path):
            continue
        exists = (path in result.files if scope == MODULE_SCOPE
                  else (path, scope) in result.tests)
        (fixed if exists else stale).append(key)
    return Verdict(new=new, fixed=fixed, stale=stale)


def growth(current_text: str, base_text: Optional[str]) -> list[str]:
    """Lines the current list has that the base's lacks. Empty when there is no
    base list (the change that introduces it) or the detector version rose."""
    if base_text is None:
        return []
    version, current = parse_allowlist(current_text)
    base_version, base = parse_allowlist(base_text)
    if version > base_version:
        return []
    return sorted(current - base)


_HINTS = {
    "no-assert": "assert on the outcome (a must-not-raise test can assert what the call returned)",
    "assert-always-true": "drop the `or True` / constant and assert the real condition",
    "assert-swallowed": "move the assertion out of the try, or re-raise from the handler",
    "returns-value": "assert instead of returning; pytest ignores the return value",
    "no-module-import": "import the module the file is named after, or rename the file",
    "hardcoded-user-path": "build the path from the repo root, a fixture or Path.home()",
}


def describe(offences: Iterable[Offence]) -> str:
    return "\n".join(f"  {o.key}   (line {o.line}: {_HINTS[o.kind]})" for o in offences)


# ---------------------------------------------------------------------------
# CLI.
# ---------------------------------------------------------------------------

def _base_text(root: Path, ref: str, rel: str) -> Optional[str]:
    env = _git_env()
    known = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet",
                            f"{ref}^{{commit}}"], capture_output=True, text=True, env=env)
    if known.returncode != 0:
        raise LookupError(ref)
    shown = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{rel}"],
                           capture_output=True, text=True, env=env)
    return shown.stdout if shown.returncode == 0 else None


def _relative(root: Path, path: str) -> str:
    """A --files entry as a path relative to `root`; absolute paths are
    resolved against it (the hook passes them, since git lists untracked
    files relative to the cwd and tracked ones relative to the top)."""
    if os.path.isabs(path):
        real = Path(os.path.realpath(path))
        try:
            return real.relative_to(root).as_posix()
        except ValueError:
            return PurePosixPath(path).as_posix()
    return PurePosixPath(path).as_posix()


def introduced(root: Path | str, ref: str, files: Iterable[str]) -> list[Offence]:
    """Offences in `files` that their version at `ref` did not have.

    For repos with no allowlist and no CI (the test-coverage-check.sh hook):
    the change's own offences, with nothing grandfathered but what was there
    before. A file new since `ref` contributes every offence it has. Raises
    LookupError when `ref` is not a commit here.
    """
    root = Path(os.path.realpath(root))
    _base_text(root, ref, DEFAULT_ALLOWLIST)  # verifies the ref
    stems = module_stems(candidate_files(root))
    wanted = test_files(root, [f for f in files if (root / f).is_file()])
    base = {rel: _base_text(root, ref, rel) for rel in wanted}
    js_now = find_js_offences({rel: _read(root, rel) for rel in wanted if is_js(rel)}, root)
    js_before = find_js_offences(
        {rel: text for rel, text in base.items() if is_js(rel) and text is not None}, root)
    out: list[Offence] = []
    for rel in wanted:
        if is_js(rel):
            now = js_now[rel].offences
            before = {o.key for o in js_before[rel].offences} if rel in js_before else set()
            out.extend(o for o in now if o.key not in before)
            continue
        try:
            now = find_offences(_read(root, rel), rel, stems).offences
        except SyntaxError:
            continue
        before = set()
        if base[rel] is not None:
            try:
                before = {o.key for o in find_offences(base[rel], rel, stems).offences}
            except SyntaxError:
                pass
        out.extend(o for o in now if o.key not in before)
    return out


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent))
    ap.add_argument("--allowlist", default=DEFAULT_ALLOWLIST,
                    help="path relative to --root (default: %(default)s)")
    ap.add_argument("--base", help="git ref whose allowlist this one may not grow past")
    ap.add_argument("--files", nargs="+", help="check only these test files (paths relative to --root)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true", help="write the first allowlist")
    mode.add_argument("--prune", action="store_true", help="drop lines of fixed or deleted tests")
    mode.add_argument("--diff-base", metavar="REF",
                      help="no allowlist: report only offences --files gained since REF")
    mode.add_argument("--shrink-only", nargs="+", metavar="LIST",
                      help="with --base: only check that these lists (paths relative to "
                           "--root) did not grow; no scan")
    args = ap.parse_args(argv)
    try:
        return _main(args)
    except JsLintUnavailable as exc:
        print(f"testsuite_lint: the JS/TS half cannot run: {exc}", file=sys.stderr)
        return 2


def _shrink_only(root: Path, base_ref: Optional[str], lists: list[str]) -> int:
    if not base_ref:
        print("--shrink-only needs --base", file=sys.stderr)
        return 2
    failed = False
    for rel in lists:
        try:
            base = _base_text(root, base_ref, rel)
        except LookupError:
            print(f"base {base_ref} is not in this checkout (CI needs fetch-depth >= 2)",
                  file=sys.stderr)
            return 2
        current = (root / rel).read_text() if (root / rel).is_file() else None
        try:
            if current is None:
                continue  # a deleted list shrank to nothing
            grown = growth(current, base)
        except ValueError as exc:
            print(f"{rel}: {exc}", file=sys.stderr)
            return 2
        if grown:
            failed = True
            print(f"{rel} grew against {base_ref}; the list may only shrink. "
                  "Fix these tests instead of listing them:")
            print("\n".join(f"  {k}" for k in grown))
    if not failed:
        print(f"testsuite_lint: {len(lists)} list(s), none grew against {base_ref}")
    return 1 if failed else 0


def _main(args: argparse.Namespace) -> int:

    root = Path(os.path.realpath(args.root))
    if args.shrink_only:
        return _shrink_only(root, args.base, args.shrink_only)
    if args.files is not None:
        args.files = [_relative(root, f) for f in args.files]

    if args.diff_base:
        if args.files is None:
            print("--diff-base needs --files", file=sys.stderr)
            return 2
        try:
            added = introduced(root, args.diff_base, args.files)
        except LookupError:
            print(f"base {args.diff_base} is not a commit in {root}", file=sys.stderr)
            return 2
        if added:
            print(f"{len(added)} test offence(s) added since {args.diff_base}:")
            print(describe(added))
            return 1
        return 0

    allow_path = root / args.allowlist
    result = scan(root, args.files)

    if args.init:
        if allow_path.exists():
            print(f"{args.allowlist} exists; --init never overwrites it (use --prune)", file=sys.stderr)
            return 2
        allow_path.write_text(format_allowlist(o.key for o in result.offences))
        print(f"wrote {len(result.offences)} entries to {allow_path}")
        return 0

    if not allow_path.exists():
        print(f"no {args.allowlist} under {root}; create it once with --init", file=sys.stderr)
        return 2
    try:
        version, allowed = parse_allowlist(allow_path.read_text())
    except ValueError as exc:
        print(f"{args.allowlist}: {exc}", file=sys.stderr)
        return 2

    if args.prune:
        found = {o.key for o in result.offences}
        keep = {k for k in allowed if k in found or (
            args.files is not None and _split_key(k)[0] not in set(args.files))}
        allow_path.write_text(format_allowlist(keep, version))
        print(f"pruned {len(allowed) - len(keep)} entries; {len(keep)} remain")
        return 0

    failed = False
    if version != DETECTOR_VERSION:
        print(f"{args.allowlist} is for detectors v{version}; this lint is "
              f"v{DETECTOR_VERSION}. Regenerate it in the change that bumped the version.")
        failed = True

    only = set(args.files) if args.files is not None else None
    verdict = check(result, allowed, only)
    if verdict.new:
        failed = True
        print(f"{len(verdict.new)} new test offence(s), not on {args.allowlist}. "
              "Fix the test; the list only shrinks:")
        print(describe(verdict.new))
    if verdict.fixed:
        failed = True
        print(f"{len(verdict.fixed)} listed test(s) no longer offend; delete their lines "
              f"from {args.allowlist} (or run with --prune):")
        print("\n".join(f"  {k}" for k in verdict.fixed))

    if args.base:
        try:
            base = _base_text(root, args.base, args.allowlist)
        except LookupError:
            print(f"base {args.base} is not in this checkout (CI needs fetch-depth >= 2)",
                  file=sys.stderr)
            return 2
        if base is None:
            print(f"base {args.base} has no allowlist: this change introduces it")
        else:
            try:
                grown = growth(allow_path.read_text(), base)
            except ValueError as exc:
                print(f"base {args.base} {args.allowlist}: {exc}", file=sys.stderr)
                return 2
            if grown:
                failed = True
                print(f"{args.allowlist} grew against {args.base}; the list may only shrink. "
                      "Fix these tests instead of listing them:")
                print("\n".join(f"  {k}" for k in grown))

    if not failed:
        print(f"testsuite_lint: {len(result.files)} test files, {len(allowed)} listed "
              f"offences, nothing new" + (f", {len(verdict.stale)} lines of deleted tests"
                                          if verdict.stale else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
