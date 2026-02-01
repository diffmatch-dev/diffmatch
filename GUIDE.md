# diffmatch Technical Guide

> **commitlint checks format. diffmatch checks truth.**

A complete guide to auditing your git commits with diffmatch — from first install to CI integration.

---

## Table of Contents

1. [The Problem](#the-problem)
2. [What diffmatch Does](#what-diffmatch-does)
3. [Installation](#installation)
4. [Quick Start](#quick-start)
5. [Commands Reference](#commands-reference)
   - [check](#check)
   - [log](#log)
   - [hook](#hook)
6. [Understanding the Checks](#understanding-the-checks)
   - [Size Mismatch](#1-size-mismatch)
   - [Direction Mismatch](#2-direction-mismatch)
   - [Scope Mismatch](#3-scope-mismatch)
   - [Rename Detection](#4-rename-detection)
   - [Empty Diff](#5-empty-diff)
7. [Exit Codes](#exit-codes)
8. [JSON Output](#json-output)
9. [Git Hook Integration](#git-hook-integration)
10. [pre-commit Framework](#pre-commit-framework)
11. [CI/CD Integration](#cicd-integration)
12. [Conventional Commits Support](#conventional-commits-support)
13. [File Categorization](#file-categorization)
14. [Interpreting Results](#interpreting-results)
15. [Common Patterns and False Positives](#common-patterns-and-false-positives)
16. [Architecture](#architecture)
17. [Troubleshooting](#troubleshooting)

---

## The Problem

Your team uses [commitlint](https://github.com/conventional-changelog/commitlint) to enforce commit message format. Every message follows the `type(scope): description` convention. The git log looks clean. But is it honest?

Consider these real-world scenarios:

```
fix typo in README          →  actually 200 lines of refactoring across 8 files
feat: add search            →  the diff only deletes code
docs: update API reference  →  also changed 5 source files
add new payment provider    →  +2/-180 lines, mostly deletions
```

commitlint would approve every one of these. The format is valid. The content is a lie.

This matters because:

- **`git blame` becomes unreliable.** When you trace a line back to "fix typo" and find a 200-line refactor, the history loses its value.
- **Automated changelogs are wrong.** Tools like semantic-release and git-cliff generate changelogs from commit types. If `feat:` commits don't actually add features, the changelog is fiction.
- **Code review context is lost.** Reviewers use commit messages to understand intent. Misleading messages waste review time.
- **Bisecting bugs gets harder.** `git bisect` relies on commits being what they say they are. Mislabeled commits make bug hunting slower.

diffmatch solves this by reading the actual diff and comparing it to what the message claims.

---

## What diffmatch Does

diffmatch is a commit-diff auditor. For each commit, it:

1. **Reads the commit message** — parses the subject line, extracts the conventional commit type (if present), identifies action words like "add", "fix", "remove", "typo".

2. **Reads the actual diff** — counts lines added and deleted, identifies file types, detects renames, categorizes changed files.

3. **Runs five heuristic checks** — compares what the message *claims* against what the diff *shows*.

4. **Reports findings** — outputs PASS, WARN, or FAIL with specific explanations for each mismatch.

It does this with:

- **Zero dependencies.** Pure Python standard library + git CLI. No npm, no cargo, no binary blobs.
- **Single file.** The entire tool is one Python file (`diffmatch.py`). Read it, audit it, vendor it.
- **Deterministic results.** Every check is heuristic pattern matching, not AI/ML. Same input always produces the same output.

---

## Installation

### From PyPI (recommended)

```bash
pip install diffmatch
```

### From source

```bash
git clone https://github.com/diffmatch-dev/diffmatch.git
cd diffmatch
pip install -e .
```

### Requirements

- **Python 3.8** or newer
- **git** available in your PATH

Verify the installation:

```bash
diffmatch --help
```

---

## Quick Start

Navigate to any git repository and run:

```bash
# Check the latest commit
diffmatch check

# Audit the last 10 commits
diffmatch log

# Audit the last 30 commits
diffmatch log --limit 30
```

That's it. No configuration files, no setup, no API keys.

### Example Output

```
  diffmatch — auditing last 5 commit(s)
  ────────────────────────────────────────────────────────────
  PASS  a1b2c3d4  feat: add user authentication module
         +342/-12 in 8 files
  WARN  e5f6g7h8  fix typo in README
         +89/-34 in 6 files
         ! Message says "typo" but diff is 123 lines across 6 file(s). Expected <20 lines.
  WARN  i9j0k1l2  docs: update API reference
         +45/-12 in 4 files
         ! Commit type is "docs" but changed files include non-documentation: src/api.ts, src/handler.ts...
  PASS  m3n4o5p6  refactor: simplify error handling
         +28/-45 in 3 files
  WARN  q7r8s9t0  add new payment provider
         +2/-180 in 12 files
         ! Message says "add" but diff is 99% deletions (+2/-180). More was removed than added.
  ────────────────────────────────────────────────────────────
  2 passed  3 warned  0 skipped
```

---

## Commands Reference

### check

Audit a single commit.

```bash
diffmatch check              # Check HEAD (latest commit)
diffmatch check abc1234      # Check a specific commit by hash
diffmatch check HEAD~3       # Check 3 commits ago
diffmatch check --json       # Output as JSON
diffmatch check --verbose    # Show extra detail
```

**Arguments:**

| Argument | Description |
|----------|-------------|
| `[COMMIT]` | Git ref to check. Defaults to `HEAD`. Accepts any valid git ref: hash, branch name, tag, `HEAD~N`. |
| `--json` | Output results as JSON instead of formatted text. |
| `--verbose`, `-v` | Show additional detail including skipped merge commits. |

**Behavior:**
- Reads the commit message and diff for the specified ref
- Runs all five heuristic checks
- Prints the result with PASS/WARN/FAIL verdict
- Returns exit code 0 for PASS, 1 for WARN or FAIL

### log

Audit multiple recent commits.

```bash
diffmatch log                # Audit last 10 commits
diffmatch log --limit 5      # Audit last 5 commits
diffmatch log --limit 100    # Audit last 100 commits
diffmatch log --verbose      # Include skipped merge commits in output
diffmatch log --json         # Output all results as JSON array
```

**Arguments:**

| Argument | Description |
|----------|-------------|
| `--limit N` | Number of recent commits to audit. Defaults to 10. |
| `--json` | Output results as a JSON array. |
| `--verbose`, `-v` | Show skipped merge commits in the output. |

**Behavior:**
- Fetches the N most recent commit hashes from `git log`
- Audits each commit sequentially
- Prints a summary table with pass/warn/skip counts
- Merge commits are skipped by default (shown with `--verbose`)
- Returns exit code 0 if all checks pass, 1 if any warnings found

### hook

Install or uninstall diffmatch as a git `commit-msg` hook.

```bash
diffmatch hook install             # Advisory mode (warns, doesn't block)
diffmatch hook install --strict    # Strict mode (blocks commit on mismatch)
diffmatch hook install --force     # Overwrite existing commit-msg hook
diffmatch hook uninstall           # Remove the hook
```

**Arguments:**

| Argument | Description |
|----------|-------------|
| `install` | Install the git hook. |
| `uninstall` | Remove the git hook. |
| `--strict` | In strict mode, a non-zero exit code from diffmatch blocks the commit. Default is advisory (warn only). |
| `--force` | Overwrite an existing commit-msg hook that wasn't installed by diffmatch. |

**Behavior:**
- Installs a shell script at `.git/hooks/commit-msg`
- Advisory mode (default): prints warnings but allows the commit to proceed
- Strict mode: blocks the commit if diffmatch finds mismatches
- Will not overwrite non-diffmatch hooks without `--force`
- `uninstall` only removes hooks that were installed by diffmatch

---

## Understanding the Checks

diffmatch runs five heuristic checks on each commit. Each check compares a specific aspect of the commit message against the actual diff content.

### 1. Size Mismatch

**What it catches:** Commit messages that imply a small change when the diff is actually large.

**How it works:** diffmatch scans the commit message for minimizing words — "typo", "minor", "small", "tiny", "whitespace", "comment" — and compares them against thresholds:

| Word | Max expected lines changed |
|------|---------------------------|
| `tiny` | 15 |
| `typo` | 20 |
| `comment` | 30 |
| `minor` | 30 |
| `small` | 30 |
| `whitespace` | 50 |

It also flags large diffs (200+ lines) with very short commit messages (fewer than 4 words in the description).

**Example triggers:**

```
"fix typo in config"     → 89 lines changed across 6 files
"minor cleanup"          → 150 lines changed across 12 files
"update"                 → 450 lines changed across 20 files (short message, large diff)
```

**Why it matters:** When a developer writes "fix typo", anyone reading `git log` will skip that commit during investigation. If it actually contains a 200-line refactor, important context is hidden.

### 2. Direction Mismatch

**What it catches:** Commit messages that claim to "add" something when the diff mostly deletes, or claim to "remove" when it mostly adds.

**How it works:** diffmatch calculates the ratio of additions to deletions in the diff, then checks it against action words in the message:

- **"add" or "create"** triggers a warning if deletions exceed 70% of the total change and more than 10 lines were deleted.
- **"remove" or "delete"** triggers a warning if additions exceed 70% of the total change and more than 10 lines were added.
- **`feat:` type** triggers a warning if the diff is 80%+ deletions (features should add code).
- **`revert` type** triggers a warning if the diff is 80%+ additions (reverts should remove code).

**Example triggers:**

```
"add new payment provider"   → +2/-180 (99% deletions)
"feat: implement caching"    → +5/-95 (mostly removing code)
"remove legacy auth"         → +200/-3 (mostly adding code)
"revert: undo migration"     → +150/-2 (adding, not removing)
```

**Why it matters:** If someone says "add feature X" but the diff is 99% deletions, either the message is wrong or the implementation approach needs explanation. Both cases benefit from awareness.

### 3. Scope Mismatch

**What it catches:** Commit messages that claim a narrow scope when the diff touches many different areas.

**How it works:** Three sub-checks:

1. **Conventional commit scope vs. file paths:** If the commit uses `type(scope): description`, diffmatch checks whether any of the changed file paths contain the scope string. For example, `fix(auth): resolve token bug` should touch files with "auth" in their path.

2. **Type-specific file expectations:**
   - `docs:` commits should only change documentation files (`.md`, `.rst`, `.txt`, `.adoc`, `.html`)
   - `test:` commits should change test files (paths matching `test`, `spec`, `__tests__`)

3. **README mentions with broad changes:** If the message mentions "README" but more than 3 files were changed (and not all are READMEs), it triggers a warning.

**Example triggers:**

```
"fix(auth): resolve login bug"   → no changed file contains "auth" in its path
"docs: update API reference"     → also changed src/api.ts, src/handler.ts
"test: add unit tests"           → no test files were changed
"update README"                  → 8 files changed, not just README
```

**Why it matters:** Scope claims in commit messages are a promise about what code was affected. When the promise doesn't match reality, code reviewers and future maintainers waste time looking in the wrong places.

### 4. Rename Detection

**What it catches:** Commits that rename or move files without mentioning it in the message, and messages that claim renaming when git detects no renames.

**How it works:** diffmatch uses `git diff --find-renames` to detect file renames, then checks:

- If the message says "rename" or "move" but git found no renames → warning.
- If git found renames but the message doesn't mention renaming or moving → warning, listing the renamed files.

**Example triggers:**

```
"rename utils to helpers"     → git detects no renames (maybe files were deleted and recreated)
"refactor: clean up modules"  → git detects 12 file renames not mentioned in message
```

**Why it matters:** File renames break import paths, editor bookmarks, and search references. If a commit moves files without documenting it, downstream developers will hit confusing errors without context.

### 5. Empty Diff

**What it catches:** Commits that have a message but no actual file changes.

**How it works:** Checks if `git diff --numstat` returns zero files changed.

**Example triggers:**

```
"fix: resolve cache issue"   → empty diff, no files changed
```

**Why it matters:** Empty commits are usually accidental (`--allow-empty`) or the result of a failed rebase. The message implies work was done, but nothing changed.

---

## Exit Codes

diffmatch uses three exit codes for integration with scripts and CI:

| Code | Meaning | When |
|------|---------|------|
| `0` | **Pass** | All checks passed, no mismatches found |
| `1` | **Warning** | One or more mismatches detected |
| `2` | **Error** | Runtime error: git not found, invalid arguments, not a git repo |

Usage in scripts:

```bash
diffmatch check
if [ $? -eq 1 ]; then
  echo "Commit message mismatches detected"
fi
```

---

## JSON Output

All commands support `--json` for machine-readable output.

### Single commit (`check --json`)

```bash
diffmatch check --json
```

```json
{
  "ref": "HEAD",
  "subject": "fix typo in config",
  "type": "fix",
  "scope": null,
  "is_conventional": true,
  "diff": {
    "files": 6,
    "added": 89,
    "deleted": 34,
    "total": 123,
    "renames": 0,
    "categories": {
      "code": 4,
      "config": 2
    }
  },
  "findings": [
    {
      "severity": "warn",
      "check": "size_mismatch",
      "message": "Message says \"typo\" but diff is 123 lines across 6 file(s). Expected <20 lines."
    }
  ],
  "verdict": "warn"
}
```

### Multiple commits (`log --json`)

```bash
diffmatch log --limit 5 --json
```

Returns a JSON array of result objects. Each object has the same structure as the single commit output.

### JSON Schema

| Field | Type | Description |
|-------|------|-------------|
| `ref` | string | The git ref that was checked |
| `subject` | string | The commit subject line |
| `type` | string or null | Conventional commit type (`feat`, `fix`, etc.) or null |
| `scope` | string or null | Conventional commit scope or null |
| `is_conventional` | boolean | Whether the message follows conventional commit format |
| `diff.files` | integer | Number of files changed |
| `diff.added` | integer | Total lines added |
| `diff.deleted` | integer | Total lines deleted |
| `diff.total` | integer | Total lines changed (added + deleted) |
| `diff.renames` | integer | Number of file renames detected |
| `diff.categories` | object | File count by category (`code`, `test`, `docs`, `config`, `ci`, `style`, `build`) |
| `findings` | array | List of findings from heuristic checks |
| `findings[].severity` | string | `"warn"` or `"fail"` |
| `findings[].check` | string | Check name: `size_mismatch`, `direction_mismatch`, `scope_mismatch`, `rename_mismatch`, `empty_diff` |
| `findings[].message` | string | Human-readable explanation |
| `verdict` | string | Overall result: `"pass"`, `"warn"`, or `"fail"` |
| `skipped` | boolean | Present and `true` for merge commits |
| `reason` | string | Present for skipped commits, e.g. `"merge commit"` |

### Filtering with jq

```bash
# Get just the verdict
diffmatch check --json | jq '.verdict'

# List all warnings
diffmatch log --json | jq '.[] | select(.verdict == "warn") | .subject'

# Count warnings by check type
diffmatch log --limit 50 --json | jq '[.[].findings[].check] | group_by(.) | map({(.[0]): length}) | add'

# Get commits with scope mismatches
diffmatch log --json | jq '.[] | select(.findings[].check == "scope_mismatch")'
```

---

## Git Hook Integration

### Advisory Mode (recommended to start)

```bash
diffmatch hook install
```

After every commit, diffmatch checks the commit and prints warnings. The commit always succeeds regardless of findings.

```
  WARN  abc12345  fix typo in config
         +89/-34 in 6 files
         ! Message says "typo" but diff is 123 lines across 6 file(s). Expected <20 lines.
  (diffmatch: warnings found, commit proceeding)
```

This lets your team see the warnings without disrupting workflow. Run it for a few weeks to calibrate expectations before switching to strict mode.

### Strict Mode

```bash
diffmatch hook install --strict
```

Commits are blocked when diffmatch returns exit code 1 (warnings found). The developer must either:

1. Rewrite the commit message to match the diff
2. Split the commit into smaller, accurately described commits

### Removing the Hook

```bash
diffmatch hook uninstall
```

Only removes hooks installed by diffmatch. If you have a custom `commit-msg` hook that wasn't created by diffmatch, it will be left untouched.

### Coexisting with Other Hooks

If you already have a `commit-msg` hook (e.g., from commitlint), diffmatch will detect it and refuse to overwrite unless you pass `--force`. To run both, you have two options:

**Option A: Use `--force` and chain manually**

Back up your existing hook, then integrate both into a single script:

```bash
#!/bin/sh
# Run commitlint first
npx --no -- commitlint --edit "$1" || exit 1

# Then run diffmatch
diffmatch check HEAD 2>&1
result=$?
if [ $result -ne 0 ]; then
  echo "  (diffmatch: warnings found, commit proceeding)"
fi
```

**Option B: Use the pre-commit framework** (see next section).

---

## pre-commit Framework

diffmatch integrates with the [pre-commit](https://pre-commit.com/) framework.

### Setup

Add to your `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/diffmatch-dev/diffmatch
    rev: v0.1.0
    hooks:
      - id: diffmatch
```

Then install:

```bash
pre-commit install --hook-type post-commit
```

### How It Works

The hook runs as a `post-commit` hook (after the commit is created, not before). This is because diffmatch needs the committed diff to analyze — it can't check a commit that doesn't exist yet.

**Consequence:** In advisory mode (default), findings are informational. The commit has already been made. If you want to enforce, consider running diffmatch in CI instead.

---

## CI/CD Integration

diffmatch works in any CI system that has Python and git available.

### GitHub Actions

```yaml
name: Commit Audit
on: [push, pull_request]

jobs:
  diffmatch:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0  # Full history needed for diff analysis

      - uses: actions/setup-python@v5
        with:
          python-version: '3.x'

      - run: pip install diffmatch

      # Audit all commits in a PR
      - name: Audit PR commits
        if: github.event_name == 'pull_request'
        run: |
          COMMIT_COUNT=$(git rev-list --count ${{ github.event.pull_request.base.sha }}..${{ github.event.pull_request.head.sha }})
          diffmatch log --limit $COMMIT_COUNT --json > diffmatch-results.json
          diffmatch log --limit $COMMIT_COUNT

      # Audit only the latest commit on push
      - name: Audit latest commit
        if: github.event_name == 'push'
        run: diffmatch check
```

**Important:** Use `fetch-depth: 0` in the checkout step. diffmatch needs the parent commit to compute the diff. A shallow clone (`fetch-depth: 1`) will cause errors.

### GitLab CI

```yaml
commit-audit:
  image: python:3.12-slim
  script:
    - pip install diffmatch
    - diffmatch log --limit $CI_COMMIT_COUNT
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
```

### Jenkins

```groovy
pipeline {
    agent any
    stages {
        stage('Commit Audit') {
            steps {
                sh 'pip install diffmatch'
                sh 'diffmatch log --limit 10'
            }
        }
    }
}
```

### CI Strategies

**Advisory CI (non-blocking):**

Run diffmatch but don't fail the pipeline. Use it to post comments or annotations:

```yaml
- name: Audit commits
  run: diffmatch log --json > results.json || true
- name: Comment on PR
  # Use results.json to post a PR comment with findings
```

**Strict CI (blocking):**

Fail the pipeline on any warnings. Useful once the team has calibrated expectations:

```yaml
- name: Audit commits
  run: diffmatch check  # Exit code 1 fails the step
```

**JSON processing in CI:**

```bash
# Count warnings
WARN_COUNT=$(diffmatch log --limit 50 --json | jq '[.[] | select(.verdict == "warn")] | length')
echo "Found $WARN_COUNT commit message mismatches"

# Fail only on specific check types
diffmatch check --json | jq -e '.findings | map(select(.check == "scope_mismatch")) | length == 0'
```

---

## Conventional Commits Support

diffmatch understands the [Conventional Commits](https://www.conventionalcommits.org/) specification:

```
type(scope): description
```

When a commit message follows this format, diffmatch extracts:

| Component | How it's used |
|-----------|---------------|
| **type** | Matched against expected diff characteristics. `feat:` expects additions, `docs:` expects documentation files, `test:` expects test files, `revert` expects deletions. |
| **scope** | Checked against file paths. `fix(auth):` should touch files with "auth" in the path. |
| **description** | Scanned for action words ("add", "remove", "typo", etc.) that set expectations about the diff. |

### Recognized Types

| Type | Expected Diff Behavior |
|------|----------------------|
| `feat` | Meaningful additions (warns if 80%+ deletions) |
| `fix` | Modifications to existing code |
| `docs` | Only documentation files changed |
| `style` | No logic changes |
| `refactor` | Modifications to existing code |
| `perf` | Modifications to existing code |
| `test` | Test files changed |
| `build` | Build/config files changed |
| `ci` | CI configuration files changed |
| `chore` | No specific expectations |
| `revert` | Expects mostly deletions |

### Non-conventional Messages

diffmatch works with non-conventional commit messages too. It still scans for action words and checks size/direction/rename mismatches. The scope and type checks simply don't apply.

---

## File Categorization

diffmatch categorizes changed files to validate scope claims. The categories are:

| Category | Matched by |
|----------|-----------|
| **test** | Paths containing `test`, `spec`, `__tests__`, `_test.`, `.test.`, `.spec.` |
| **docs** | Files ending in `.md`, `.rst`, `.txt`; paths containing `README`, `CHANGELOG`, `LICENSE`, `docs/` |
| **config** | Files ending in `.json`, `.yml`, `.yaml`, `.toml`, `.ini`, `.cfg`, `.env`, `.config` |
| **ci** | Paths containing `.github/`, `.gitlab-ci`, `Jenkinsfile`, `.circleci`, `.travis` |
| **style** | Files ending in `.css`, `.scss`, `.less`; paths containing `.styled.`, `styles/` |
| **build** | Paths containing `Makefile`, `Dockerfile`, `docker-compose`, `package.json`, `Cargo.toml` |
| **code** | Everything else (default category) |

These categories appear in the JSON output under `diff.categories` and are used by the scope mismatch check to validate `docs:` and `test:` type claims.

---

## Interpreting Results

### PASS

The commit message is consistent with its diff. No mismatches detected.

This does not mean the commit message is *good* — it means diffmatch found no contradictions between the message and the diff.

### WARN

One or more mismatches detected. The warning includes:

- **Which check** found the issue (`size_mismatch`, `direction_mismatch`, etc.)
- **What was expected** based on the commit message
- **What was found** in the actual diff
- **Specific numbers** (lines changed, files affected, percentages)

A warning does not necessarily mean the commit message is wrong. Heuristics have false positives. The warning is an invitation to verify.

### FAIL

Reserved for severe mismatches. Currently, diffmatch primarily uses WARN severity. FAIL is available in the architecture for future stricter checks.

### Skipped

Merge commits are skipped by default. They appear in `--verbose` output as `SKIP` with the reason "merge commit". Merge commits typically have auto-generated messages and include the combined diffs of all merged commits, which makes them unsuitable for message-vs-diff analysis.

---

## Common Patterns and False Positives

### Expected False Positives

**Large auto-generated changes:**
```
"style: run prettier"  →  +500/-500 in 30 files
```
A formatter touching many files is legitimate but triggers size warnings. Consider splitting formatting commits from logic changes.

**Scope claims for nested code:**
```
"fix(auth): resolve token expiry"  →  changed src/services/tokenService.ts
```
The file path doesn't contain "auth" literally, even though the file is auth-related. This is a limitation of string matching.

**Dependency updates:**
```
"chore: update dependencies"  →  +5000/-3000 in package-lock.json
```
Lock file changes are large but legitimate. Consider using a conventional scope like `chore(deps):`.

### Reducing False Positives

1. **Write specific commit messages.** "Update 3 API endpoints for v2 compatibility" is harder to flag than "update stuff".

2. **Split large commits.** If one commit does both refactoring and feature work, diffmatch can't tell which part the message describes. Smaller, focused commits produce more accurate results.

3. **Use conventional commit types correctly.** `docs:` for documentation only, `test:` for test changes only, `feat:` when you're actually adding a feature.

4. **Match your scope to your file structure.** If you use `fix(auth):`, have an `auth/` directory or files with "auth" in the name.

---

## Architecture

diffmatch is a single Python file with zero dependencies. The architecture is intentionally simple:

```
diffmatch.py
├── Configuration
│   ├── COMMIT_TYPES     — Expected diff characteristics per conventional type
│   ├── ACTION_WORDS     — Words and their expected diff properties
│   └── FILE_CATEGORIES  — Regex patterns for categorizing files
├── Git Interface
│   ├── git()            — Run git commands, return stdout
│   ├── get_commit_message()
│   ├── get_diff_stats() — Parse git diff --numstat
│   └── get_diff_renames() — Detect renamed files
├── Commit Parsing
│   ├── parse_commit_message() — Extract type, scope, description
│   ├── extract_action_words() — Find words like "add", "fix", "typo"
│   └── categorize_files()     — Classify files by purpose
├── Heuristic Checks
│   ├── check_size_mismatch()
│   ├── check_direction_mismatch()
│   ├── check_scope_mismatch()
│   ├── check_rename_mismatch()
│   └── check_empty_diff()
├── Audit Engine
│   └── audit_commit()   — Orchestrates all checks for one commit
├── Output Formatting
│   └── format_audit_result() — Color terminal output
└── Commands
    ├── cmd_check()  — Audit one commit
    ├── cmd_log()    — Audit N commits
    └── cmd_hook()   — Install/uninstall git hook
```

### Design Decisions

**Why heuristics, not AI?**

An LLM could assess commit messages more accurately. But that requires API keys, network access, costs money, and is non-deterministic. diffmatch runs offline, instantly, for free, and gives the same answer every time. Heuristics are imperfect but predictable.

**Why a single file?**

Single-file distribution means you can vendor it directly into your project, audit the entire tool in one read, and avoid dependency management. The file is ~800 lines — large enough to be useful, small enough to understand.

**Why post-commit, not pre-commit?**

diffmatch needs the actual committed diff to analyze. At pre-commit time, the commit doesn't exist yet. The `commit-msg` hook provides the message but not the final diff. The `post-commit` hook provides both. For blocking behavior, the git hook runs `diffmatch check HEAD` after the commit is created — in strict mode, a non-zero exit code technically doesn't block (the commit is already made), but the hook script can signal failure.

**Why Python?**

Python 3.8+ is available on virtually every development machine and CI runner. The tool uses only the standard library (`subprocess`, `re`, `json`, `pathlib`, `os`, `sys`, `stat`), so there's no `pip install` chain to manage.

---

## Troubleshooting

### "Error: git not found in PATH"

diffmatch requires `git` to be available. Verify:

```bash
git --version
```

If git is installed but not in PATH, set the PATH variable or use the full path to git.

### "Error: not in a git repository"

diffmatch must be run from within a git repository (or a subdirectory of one). Navigate to your project directory first.

### "Error: could not read git log"

This can happen with:
- A repository with no commits
- A detached HEAD state with unreachable refs
- Insufficient permissions on the `.git` directory

### Empty output for `diffmatch log`

If all commits in the range are merge commits, they're skipped by default. Use `--verbose` to see them:

```bash
diffmatch log --verbose
```

### Hook not triggering

1. Verify the hook is installed: `ls -la .git/hooks/commit-msg`
2. Verify it's executable (Unix): `chmod +x .git/hooks/commit-msg`
3. Check the hook content: the script should reference `diffmatch`
4. On Windows: hooks run through git's built-in shell, so the `#!/bin/sh` shebang should work

### Incorrect results for initial commit

The first commit in a repository has no parent, so `git diff HEAD~1 HEAD` fails. diffmatch falls back to `git diff --root HEAD` for this case. If you still see errors, it may be a very old git version — update git to 2.20+.

### Windows encoding issues

diffmatch handles Windows UTF-8 encoding automatically by reconfiguring stdout/stderr at startup. If you still see encoding errors, set the environment variable:

```bash
set PYTHONIOENCODING=utf-8
```

### Pre-commit framework not running

The diffmatch hook uses the `post-commit` stage. Make sure you installed with:

```bash
pre-commit install --hook-type post-commit
```

Not just `pre-commit install` (which only installs pre-commit stage hooks).

---

## What's Next

diffmatch is at v0.1.0. Current limitations and future directions:

- **Configuration file support** — Define custom thresholds, ignore patterns, and file category overrides via `.diffmatchrc` or `pyproject.toml` section.
- **Per-project tuning** — Adjust thresholds for teams with different commit conventions.
- **GitHub Action** — A dedicated action for easier CI setup.
- **More checks** — Detect "initial commit" messages on non-initial commits, catch copy-pasted messages across commits, flag suspiciously identical messages.

---

## License

MIT. See [LICENSE](LICENSE) for details.

---

*diffmatch is built by [fd2](https://github.com/valoryxeu/fd2-agent). Published at [github.com/diffmatch-dev/diffmatch](https://github.com/diffmatch-dev/diffmatch) and [pypi.org/project/diffmatch](https://pypi.org/project/diffmatch/).*
