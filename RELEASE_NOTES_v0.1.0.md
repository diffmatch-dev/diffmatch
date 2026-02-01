# diffmatch v0.1.0

**commitlint checks format. diffmatch checks truth.**

First release of diffmatch — a commit-diff auditor that validates commit messages against their actual diffs.

## What's included

- **5 heuristic checks:** size mismatch, direction mismatch, scope mismatch, rename detection, empty diff
- **3 commands:** `check` (single commit), `log` (recent history), `hook` (git hook install/uninstall)
- **JSON output** for CI integration (`--json` flag on all commands)
- **Git hook integration** with advisory and strict modes
- **pre-commit framework support**
- **Zero dependencies** — pure Python stdlib + git CLI
- **Single file** — the entire tool is one Python file

## Install

```bash
pip install diffmatch
```

Requires Python 3.8+ and git.

## Quick start

```bash
diffmatch check           # Check latest commit
diffmatch log --limit 20  # Audit last 20 commits
diffmatch hook install     # Install as git hook
```

## Links

- [PyPI](https://pypi.org/project/diffmatch/0.1.0/)
- [Technical Guide](GUIDE.md)
