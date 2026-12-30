#!/usr/bin/env node
// JS/TS half of testsuite_lint.py: the same ratchet, for vitest / jest /
// node:test files. testsuite_lint.py runs this once per scan, hands it the
// test files' sources on stdin and reads one JSON object per file back:
//
//   {"path": "src/x.test.ts", "tests": ["suite > name", ...],
//    "offences": [{"scope": "suite > name", "kind": "no-assert", "line": 12}, ...]}
//
// It parses with the TypeScript compiler API, never a regex, and gates only
// what that gets right (triage ledger 2026-11-14, JS/TS leftover of part 1):
//
//   no-assert           an it()/test() whose callback makes no expect*/assert*
//                       call, no fail(), no throw, and calls no helper in the
//                       same file that does. A call merely named assert* or
//                       expect* counts here (an imported helper), but not in
//                       the swallowed check: it is as often the code under
//                       test (assertExpectedOld).
//   assert-always-true  expect(true).toBe(true), expect(1).toBeTruthy(),
//                       expect(x || true).toBeTruthy(), assert(true),
//                       assert.ok(x || true): an assertion that holds whatever
//                       the code under test does.
//   assert-swallowed    every expectation sits in a catch block or a
//                       .catch() callback (it passes when nothing throws), or
//                       an expectation sits in a try whose catch neither
//                       rethrows nor asserts. expect.assertions(n) /
//                       expect.hasAssertions() in the test make it sound.
//
// Skipped tests (.skip, .todo, .fails) are not tests here: they report as
// skipped, not passed. A test whose callback is not in the file (it('x', fn)
// with fn imported) is counted but not judged.
//
// typescript is resolved from the scanned repo first (every TS repo here has
// it), then from this file's own node_modules (a devDependency here; CI runs
// `npm install`). Neither: exit 3 with a message, never an empty result.
//
// Usage: node testsuite_lint_js.mjs --root <repo>   with JSON
//        [{"path": "src/x.test.ts", "source": "..."}, ...] on stdin. Sources
//        come on stdin so diff mode can hand over a file's base version.
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const TEST_ROOTS = new Set(["it", "test"]);
const SUITE_ROOTS = new Set(["describe", "suite", "context"]);
const NOT_RUN = new Set(["skip", "todo", "fails"]);
const GUARDS = new Set(["assertions", "hasAssertions"]);

export function loadTypescript(root) {
  for (const base of [join(resolve(root), "package.json"), import.meta.url]) {
    try {
      return createRequire(base)("typescript");
    } catch {
      // try the next place
    }
  }
  return null;
}

/** The identifiers of a callee chain: expect(x).not.toBe -> ["expect"] for the
 *  inner call; t.assert.ok -> ["t", "assert", "ok"]. Calls in the chain are
 *  looked through: it.each(rows) -> ["it", "each"]. */
function chain(ts, expr) {
  const names = [];
  let node = expr;
  for (;;) {
    if (ts.isPropertyAccessExpression(node)) {
      names.unshift(node.name.text);
      node = node.expression;
    } else if (ts.isCallExpression(node)) {
      node = node.expression;
    } else if (ts.isIdentifier(node)) {
      names.unshift(node.text);
      return names;
    } else if (ts.isParenthesizedExpression(node) || ts.isNonNullExpression(node)) {
      node = node.expression;
    } else {
      return names;
    }
  }
}

function isFunctionLike(ts, node) {
  return ts.isArrowFunction(node) || ts.isFunctionExpression(node);
}

function normName(text) {
  return text.replace(/\s+/g, " ").trim();
}

function titleOf(ts, call, sf) {
  const first = call.arguments[0];
  if (!first || isFunctionLike(ts, first)) return "<anonymous>";
  if (ts.isStringLiteral(first) || ts.isNoSubstitutionTemplateLiteral(first)) {
    return normName(first.text) || "<anonymous>";
  }
  return normName(first.getText(sf));
}

/** Same-file functions by name: declarations, `const f = () => {}`,
 *  `const f = function () {}` and class methods. */
function localFunctions(ts, sf) {
  const defs = new Map();
  const add = (name, fn) => {
    if (!defs.has(name)) defs.set(name, []);
    defs.get(name).push(fn);
  };
  const visit = (node) => {
    if (ts.isFunctionDeclaration(node) && node.name && node.body) add(node.name.text, node);
    else if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer
             && isFunctionLike(ts, node.initializer)) add(node.name.text, node.initializer);
    else if (ts.isMethodDeclaration(node) && node.body && ts.isIdentifier(node.name)) add(node.name.text, node);
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return defs;
}

function calleeIsAssertion(ts, call) {
  const names = chain(ts, call.expression);
  if (names.some((n) => n.startsWith("expect") || n.startsWith("assert"))) return true;
  return names.length > 0 && names[names.length - 1] === "fail";
}

/** A test framework's own assertion: expect(...)..., assert(...), assert.x(...),
 *  t.assert.x(...), fail(). Not a call that merely has an assert* name: that is
 *  as often the code under test (assertExpectedOld, assertPlanLinkShape). */
function isFrameworkAssertion(ts, call) {
  const names = chain(ts, call.expression);
  return names[0] === "expect" || names.includes("assert") || names[names.length - 1] === "fail";
}

function lastName(ts, call) {
  const names = chain(ts, call.expression);
  return names.length ? names[names.length - 1] : "";
}

function forEachDescendant(ts, node, fn) {
  const visit = (n) => {
    fn(n);
    ts.forEachChild(n, visit);
  };
  ts.forEachChild(node, visit);
}

/** Names of same-file functions that assert, directly or through each other. */
function assertingHelpers(ts, defs) {
  const asserting = new Set();
  let changed = true;
  while (changed) {
    changed = false;
    for (const [name, nodes] of defs) {
      if (asserting.has(name)) continue;
      if (nodes.some((fn) => assertionSites(ts, fn, asserting).length > 0)) {
        asserting.add(name);
        changed = true;
      }
    }
  }
  return asserting;
}

/** Every node in `fn` that can fail the test: an assertion call, a call to an
 *  asserting helper, a throw. */
function assertionSites(ts, fn, helpers) {
  const sites = [];
  forEachDescendant(ts, fn, (n) => {
    if (ts.isThrowStatement(n)) sites.push(n);
    else if (ts.isCallExpression(n) && (calleeIsAssertion(ts, n) || helpers.has(lastName(ts, n)))) {
      sites.push(n);
    }
  });
  return sites;
}

function hasGuard(ts, fn) {
  let found = false;
  forEachDescendant(ts, fn, (n) => {
    if (ts.isCallExpression(n)) {
      const names = chain(ts, n.expression);
      if (names[0] === "expect" && GUARDS.has(names[names.length - 1])) found = true;
    }
  });
  return found;
}

// ---- always-true -----------------------------------------------------------

const UNKNOWN = Symbol("unknown");
const TRUTHY = Symbol("truthy"); // value unknown, truthiness known (x || true)

function constValue(ts, node) {
  while (ts.isParenthesizedExpression(node)) node = node.expression;
  if (node.kind === ts.SyntaxKind.TrueKeyword) return true;
  if (node.kind === ts.SyntaxKind.FalseKeyword) return false;
  if (node.kind === ts.SyntaxKind.NullKeyword) return null;
  if (ts.isIdentifier(node) && node.text === "undefined") return undefined;
  if (ts.isNumericLiteral(node)) return Number(node.text);
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
    const inner = constValue(ts, node.operand);
    if (inner === UNKNOWN) return UNKNOWN;
    return !truthy(inner);
  }
  if (ts.isBinaryExpression(node)) {
    const op = node.operatorToken.kind;
    if (op === ts.SyntaxKind.BarBarToken) {
      const l = constValue(ts, node.left);
      const r = constValue(ts, node.right);
      if (l !== UNKNOWN && l !== TRUTHY) return truthy(l) ? l : r;
      if (l === TRUTHY || (r !== UNKNOWN && truthy(r))) return TRUTHY;
      return UNKNOWN;
    }
    if (op === ts.SyntaxKind.AmpersandAmpersandToken) {
      const l = constValue(ts, node.left);
      const r = constValue(ts, node.right);
      if (l !== UNKNOWN && l !== TRUTHY && !truthy(l)) return l;
      if ((l === TRUTHY || (l !== UNKNOWN && truthy(l))) && (r === TRUTHY || (r !== UNKNOWN && truthy(r)))) {
        return r === TRUTHY ? TRUTHY : r;
      }
      return UNKNOWN;
    }
  }
  return UNKNOWN;
}

function truthy(v) {
  return v === TRUTHY ? true : Boolean(v);
}

function known(v) {
  return v !== UNKNOWN;
}

/** True when an expect(<subject>) chain holds whatever the code does. */
function expectAlwaysPasses(ts, expectCall) {
  if (expectCall.arguments.length === 0) return false;
  const subject = constValue(ts, expectCall.arguments[0]);
  if (!known(subject)) return false;
  let node = expectCall;
  let negated = false;
  for (;;) {
    const parent = node.parent;
    if (parent && ts.isPropertyAccessExpression(parent) && parent.expression === node) {
      const name = parent.name.text;
      if (name === "not") {
        negated = !negated;
        node = parent;
        continue;
      }
      if (name === "resolves" || name === "rejects" || name === "soft") return false;
      const call = parent.parent;
      if (!call || !ts.isCallExpression(call) || call.expression !== parent) return false;
      const verdict = matcherVerdict(ts, name, subject, call.arguments);
      if (verdict === null) return false;
      return negated ? !verdict : verdict;
    }
    return false;
  }
}

function matcherVerdict(ts, matcher, subject, args) {
  switch (matcher) {
    case "toBeTruthy":
      return truthy(subject);
    case "toBeFalsy":
      return !truthy(subject);
    case "toBeDefined":
      return subject === TRUTHY ? true : subject !== undefined;
    case "toBeUndefined":
      return subject === TRUTHY ? false : subject === undefined;
    case "toBeNull":
      return subject === TRUTHY ? false : subject === null;
    case "toBe":
    case "toEqual":
    case "toStrictEqual": {
      if (subject === TRUTHY || args.length !== 1) return null;
      const expected = constValue(ts, args[0]);
      if (!known(expected) || expected === TRUTHY) return null;
      return Object.is(subject, expected);
    }
    default:
      return null;
  }
}

/** assert(true), assert.ok(x || true), assert.equal(1, 1). */
function assertAlwaysPasses(ts, call) {
  const names = chain(ts, call.expression);
  const last = names[names.length - 1];
  if (!names.includes("assert")) return false;
  if (last === "assert" || last === "ok") {
    const v = call.arguments.length ? constValue(ts, call.arguments[0]) : UNKNOWN;
    return known(v) && truthy(v);
  }
  if (["equal", "strictEqual", "deepEqual", "deepStrictEqual"].includes(last) && call.arguments.length >= 2) {
    const a = constValue(ts, call.arguments[0]);
    const b = constValue(ts, call.arguments[1]);
    return known(a) && known(b) && a !== TRUTHY && b !== TRUTHY && Object.is(a, b);
  }
  return false;
}

function hasAlwaysTrue(ts, fn) {
  let found = false;
  forEachDescendant(ts, fn, (n) => {
    if (found || !ts.isCallExpression(n)) return;
    if (ts.isIdentifier(n.expression) && n.expression.text === "expect") {
      if (expectAlwaysPasses(ts, n)) found = true;
    } else if (assertAlwaysPasses(ts, n)) {
      found = true;
    }
  });
  return found;
}

// ---- swallowed -------------------------------------------------------------

/** The site runs only when something threw: inside a catch clause, or a
 *  function passed to .catch(). */
function inCatch(ts, site, fn) {
  for (let n = site; n && n !== fn; n = n.parent) {
    if (ts.isCatchClause(n)) return true;
    if (isFunctionLike(ts, n) && n.parent && ts.isCallExpression(n.parent)
        && n.parent.arguments.includes(n) && lastName(ts, n.parent) === "catch") {
      return true;
    }
  }
  return false;
}

/** The site sits in a try block whose catch neither rethrows nor asserts. */
function swallowedByTry(ts, site, fn, helpers) {
  for (let n = site; n && n !== fn; n = n.parent) {
    const parent = n.parent;
    if (parent && ts.isTryStatement(parent) && parent.tryBlock === n && parent.catchClause) {
      if (assertionSites(ts, parent.catchClause, helpers).length === 0) return true;
    }
  }
  return false;
}

function hasSwallowed(ts, fn, sites, helpers) {
  // Only what certainly asserts: a call merely named assert* is as often the
  // code under test, and it runs in the try on purpose.
  const strict = sites.filter((s) => ts.isThrowStatement(s)
    || isFrameworkAssertion(ts, s) || helpers.has(lastName(ts, s)));
  if (strict.length === 0 || hasGuard(ts, fn)) return false;
  if (strict.every((s) => inCatch(ts, s, fn))) return true;
  return strict.some((s) => ts.isCallExpression(s) && isFrameworkAssertion(ts, s)
    && swallowedByTry(ts, s, fn, helpers));
}

// ---- the file --------------------------------------------------------------

export function findOffences(ts, source, relPath) {
  const kind = /\.tsx$/.test(relPath) ? ts.ScriptKind.TSX
    : /\.jsx$/.test(relPath) ? ts.ScriptKind.JSX
    : /\.[cm]?ts$/.test(relPath) ? ts.ScriptKind.TS : ts.ScriptKind.JS;
  const sf = ts.createSourceFile(relPath, source, ts.ScriptTarget.Latest, true, kind);
  const defs = localFunctions(ts, sf);
  const helpers = assertingHelpers(ts, defs);
  const tests = new Set();
  const offences = [];
  const seen = new Set();
  const add = (scope, k, node) => {
    const key = `${scope}\u0000${k}`;
    if (seen.has(key)) return;
    seen.add(key);
    offences.push({ scope, kind: k, line: sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1 });
  };

  const callbackOf = (call) => {
    for (const arg of call.arguments.slice(1)) {
      if (isFunctionLike(ts, arg)) return arg;
      if (ts.isIdentifier(arg)) {
        const local = defs.get(arg.text);
        return local && local.length === 1 ? local[0] : undefined;
      }
    }
    return undefined;
  };

  const visit = (node, suites) => {
    if (ts.isCallExpression(node)) {
      const names = chain(ts, node.expression);
      const root = names[0];
      const runs = !names.slice(1).some((n) => NOT_RUN.has(n));
      if (SUITE_ROOTS.has(root) && runs) {
        const cb = node.arguments.slice(1).find((a) => isFunctionLike(ts, a));
        if (cb) {
          visit(cb.body, [...suites, titleOf(ts, node, sf)]);
          return;
        }
      }
      if (SUITE_ROOTS.has(root) && !runs) return;
      if (TEST_ROOTS.has(root) && names.slice(1).every((n) => !["extend", "use"].includes(n))) {
        const first = node.arguments[0];
        const hasCallback = node.arguments.length >= 2 || (first && isFunctionLike(ts, first));
        if (!runs || !hasCallback) return;
        const scope = [...suites, titleOf(ts, node, sf)].join(" > ");
        tests.add(scope);
        const cb = first && isFunctionLike(ts, first) ? first : callbackOf(node);
        if (!cb) return; // defined elsewhere: counted, not judged
        const sites = assertionSites(ts, cb, helpers);
        if (sites.length === 0) add(scope, "no-assert", node);
        if (hasAlwaysTrue(ts, cb)) add(scope, "assert-always-true", node);
        if (hasSwallowed(ts, cb, sites, helpers)) add(scope, "assert-swallowed", node);
        return;
      }
    }
    ts.forEachChild(node, (child) => visit(child, suites));
  };
  visit(sf, []);
  return { path: relPath, tests: [...tests].sort(), offences };
}

function main(argv) {
  const i = argv.indexOf("--root");
  if (i < 0 || !argv[i + 1]) {
    process.stderr.write("usage: testsuite_lint_js.mjs --root <repo>  (JSON [{path, source}] on stdin)\n");
    return 2;
  }
  const root = argv[i + 1];
  const ts = loadTypescript(root);
  if (!ts) {
    process.stderr.write(`typescript is not installed under ${root} or next to `
      + `${fileURLToPath(import.meta.url)}; run \`npm install\` in either so the JS/TS test lint can parse\n`);
    return 3;
  }
  const files = JSON.parse(readFileSync(0, "utf8"));
  const out = files.map((f) => findOffences(ts, f.source, f.path));
  process.stdout.write(JSON.stringify(out));
  return 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
