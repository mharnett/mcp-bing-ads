// ============================================
// CI guard: test.yml runs quality-control's test-offence lint, and the
// vendored copy is the one its README names.
// ============================================
// The lint (.github/testsuite-lint/) fails a change whose JS/TS test files gain
// a test that cannot fail: no assertion, expect(true), an expect swallowed by
// a catch. The Claude Code Stop hook runs it in sessions; this job is what
// checks a pull request made anywhere else. Deleting the job, or editing the
// vendored files here instead of in quality-control, turns this red.

import { describe, it, expect } from "vitest";
import { readFileSync } from "fs";
import { createHash } from "crypto";
import { fileURLToPath } from "url";
import path from "path";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const LINT_DIR = path.join(ROOT, ".github/testsuite-lint");
const wf = readFileSync(path.join(ROOT, ".github/workflows/test.yml"), "utf-8");

/** The text of one top-level job: from its `  name:` line to the next job. */
function job(name) {
  const start = wf.search(new RegExp(`^  ${name}:\\s*$`, "m"));
  if (start < 0) return "";
  const rest = wf.slice(start + 1);
  const next = rest.search(/^  [\w-]+:\s*$/m);
  return next < 0 ? rest : rest.slice(0, next);
}

describe("test.yml test-lint job", () => {
  const lint = job("test-lint");

  it("exists", () => {
    expect(lint).not.toBe("");
  });

  it("runs the vendored lint in diff mode against the change's base", () => {
    expect(lint).toContain("python3 .github/testsuite-lint/testsuite_lint.py");
    expect(lint).toContain('--diff-base "$BASE"');
    expect(lint).toContain(
      "BASE: ${{ github.event.pull_request.base.sha || github.event.before }}",
    );
  });

  it("checks out full history, so the base commit is there", () => {
    expect(lint).toMatch(/fetch-depth:\s*0/);
  });

  it("installs the repo's dependencies, where the lint finds typescript", () => {
    expect(lint).toMatch(/- run: npm ci\b/);
  });
});

describe("vendored lint", () => {
  const readme = readFileSync(path.join(LINT_DIR, "README.txt"), "utf-8");

  for (const file of ["testsuite_lint.py", "testsuite_lint_js.mjs"]) {
    it(`${file} matches the sha256 its README records`, () => {
      const want = readme.match(new RegExp(`sha256 ([0-9a-f]{64})  ${file.replace(".", "\\.")}`));
      expect(want, `README.txt has no sha256 line for ${file}`).not.toBeNull();
      const got = createHash("sha256")
        .update(readFileSync(path.join(LINT_DIR, file)))
        .digest("hex");
      expect(got).toBe(want[1]);
    });
  }
});
