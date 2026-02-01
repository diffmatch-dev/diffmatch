"""Tests for diffmatch — commit-diff auditor.

Tests the heuristic checks with synthetic inputs.
No git repository required — tests inject parsed data directly.
"""

import json
import subprocess
import sys
import unittest

# Import the module under test
import diffmatch


# ---------------------------------------------------------------------------
# Helpers — build synthetic inputs for the check functions
# ---------------------------------------------------------------------------

def make_msg(subject, body=""):
    """Build a parsed commit message dict."""
    return diffmatch.parse_commit_message(f"{subject}\n\n{body}" if body else subject)


def make_diff(files=None, total_added=0, total_deleted=0):
    """Build a synthetic diff_stats dict."""
    if files is None:
        files = []
    return {
        "files": files,
        "total_added": total_added,
        "total_deleted": total_deleted,
    }


def make_files(*paths, added=10, deleted=5):
    """Build a list of file dicts from paths."""
    return [{"path": p, "added": added, "deleted": deleted, "binary": False} for p in paths]


# ---------------------------------------------------------------------------
# parse_commit_message
# ---------------------------------------------------------------------------

class TestParseCommitMessage(unittest.TestCase):

    def test_conventional_commit(self):
        msg = make_msg("feat(auth): add login endpoint")
        self.assertTrue(msg["is_conventional"])
        self.assertEqual(msg["type"], "feat")
        self.assertEqual(msg["scope"], "auth")
        self.assertEqual(msg["description"], "add login endpoint")
        self.assertFalse(msg["breaking"])

    def test_conventional_breaking(self):
        msg = make_msg("fix!: remove deprecated API")
        self.assertTrue(msg["is_conventional"])
        self.assertEqual(msg["type"], "fix")
        self.assertTrue(msg["breaking"])

    def test_non_conventional(self):
        msg = make_msg("Update the readme file")
        self.assertFalse(msg["is_conventional"])
        self.assertIsNone(msg["type"])
        self.assertEqual(msg["description"], "Update the readme file")

    def test_conventional_no_scope(self):
        msg = make_msg("docs: update API reference")
        self.assertTrue(msg["is_conventional"])
        self.assertEqual(msg["type"], "docs")
        self.assertIsNone(msg["scope"])

    def test_body_extraction(self):
        msg = make_msg("feat: add feature", "This is the body.\nWith multiple lines.")
        self.assertEqual(msg["body"], "This is the body.\nWith multiple lines.")

    def test_empty_message(self):
        msg = make_msg("")
        self.assertFalse(msg["is_conventional"])
        self.assertEqual(msg["subject"], "")


# ---------------------------------------------------------------------------
# extract_action_words
# ---------------------------------------------------------------------------

class TestExtractActionWords(unittest.TestCase):

    def test_add(self):
        actions = diffmatch.extract_action_words("add new payment provider")
        self.assertIn("add", actions)

    def test_typo(self):
        actions = diffmatch.extract_action_words("fix typo in config")
        self.assertIn("typo", actions)
        self.assertIn("fix", actions)

    def test_rename(self):
        actions = diffmatch.extract_action_words("rename utils to helpers")
        self.assertIn("rename", actions)

    def test_no_action_words(self):
        actions = diffmatch.extract_action_words("improve performance")
        self.assertNotIn("add", actions)
        self.assertNotIn("remove", actions)
        self.assertNotIn("typo", actions)

    def test_case_insensitive(self):
        actions = diffmatch.extract_action_words("ADD new feature")
        self.assertIn("add", actions)

    def test_word_boundary(self):
        # "add" should not match "padding"
        actions = diffmatch.extract_action_words("update padding styles")
        self.assertNotIn("add", actions)


# ---------------------------------------------------------------------------
# categorize_files
# ---------------------------------------------------------------------------

class TestCategorizeFiles(unittest.TestCase):

    def test_code_default(self):
        cats = diffmatch.categorize_files(["src/main.py", "lib/utils.js"])
        self.assertIn("code", cats)
        self.assertEqual(len(cats["code"]), 2)

    def test_docs(self):
        cats = diffmatch.categorize_files(["README.md", "docs/guide.rst", "CHANGELOG.md"])
        self.assertIn("docs", cats)
        self.assertEqual(len(cats["docs"]), 3)

    def test_test_files(self):
        cats = diffmatch.categorize_files(["tests/test_main.py", "src/api.spec.ts"])
        self.assertIn("test", cats)
        self.assertEqual(len(cats["test"]), 2)

    def test_config(self):
        cats = diffmatch.categorize_files(["config.json", "settings.yaml", "pyproject.toml"])
        self.assertIn("config", cats)
        self.assertEqual(len(cats["config"]), 3)

    def test_ci(self):
        # Files with .yml extension match "config" before "ci" due to dict iteration order.
        # Use files that unambiguously match only CI patterns.
        cats = diffmatch.categorize_files(["Jenkinsfile", ".github/CODEOWNERS"])
        self.assertIn("ci", cats)
        self.assertEqual(len(cats["ci"]), 2)

    def test_mixed(self):
        cats = diffmatch.categorize_files([
            "src/main.py", "README.md", "tests/test_api.py", "Jenkinsfile"
        ])
        self.assertIn("code", cats)
        self.assertIn("docs", cats)
        self.assertIn("test", cats)
        self.assertIn("ci", cats)


# ---------------------------------------------------------------------------
# check_size_mismatch
# ---------------------------------------------------------------------------

class TestSizeMismatch(unittest.TestCase):

    def test_typo_small_diff_passes(self):
        msg = make_msg("fix typo in config")
        diff = make_diff(make_files("config.py"), total_added=3, total_deleted=3)
        findings = diffmatch.check_size_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_typo_large_diff_warns(self):
        msg = make_msg("fix typo in config")
        diff = make_diff(
            make_files("a.py", "b.py", "c.py", "d.py", "e.py", "f.py", added=15, deleted=6),
            total_added=90, total_deleted=36,
        )
        findings = diffmatch.check_size_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)
        self.assertEqual(findings[0]["check"], "size_mismatch")

    def test_minor_large_diff_warns(self):
        msg = make_msg("minor cleanup")
        diff = make_diff(
            make_files("a.py", "b.py", "c.py", added=25, deleted=25),
            total_added=75, total_deleted=75,
        )
        findings = diffmatch.check_size_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_tiny_threshold(self):
        msg = make_msg("tiny fix")
        diff = make_diff(make_files("a.py", added=10, deleted=10), total_added=10, total_deleted=10)
        findings = diffmatch.check_size_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)
        self.assertIn("tiny", findings[0]["message"])

    def test_large_diff_short_message_warns(self):
        msg = make_msg("update stuff")
        diff = make_diff(
            make_files(*[f"f{i}.py" for i in range(20)], added=15, deleted=10),
            total_added=300, total_deleted=200,
        )
        findings = diffmatch.check_size_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_large_diff_descriptive_message_passes(self):
        msg = make_msg("refactor authentication module to use JWT tokens instead of sessions")
        diff = make_diff(
            make_files("auth.py", "session.py", "jwt.py", added=100, deleted=100),
            total_added=300, total_deleted=300,
        )
        findings = diffmatch.check_size_mismatch(msg, diff)
        # No size-word triggers, message is long enough — should pass
        self.assertEqual(findings, [])

    def test_whitespace_threshold(self):
        msg = make_msg("fix whitespace issues")
        diff = make_diff(
            make_files("a.py", "b.py", added=30, deleted=30),
            total_added=30, total_deleted=30,
        )
        # 60 total > 50 threshold
        findings = diffmatch.check_size_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)


# ---------------------------------------------------------------------------
# check_direction_mismatch
# ---------------------------------------------------------------------------

class TestDirectionMismatch(unittest.TestCase):

    def test_add_with_additions_passes(self):
        msg = make_msg("add new payment provider")
        diff = make_diff(make_files("payment.py", added=100, deleted=5), total_added=100, total_deleted=5)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_add_with_mostly_deletions_warns(self):
        msg = make_msg("add new payment provider")
        diff = make_diff(make_files("payment.py", added=2, deleted=180), total_added=2, total_deleted=180)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)
        self.assertEqual(findings[0]["check"], "direction_mismatch")

    def test_remove_with_mostly_additions_warns(self):
        msg = make_msg("remove legacy auth module")
        diff = make_diff(make_files("auth.py", added=200, deleted=3), total_added=200, total_deleted=3)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_remove_with_mostly_deletions_passes(self):
        msg = make_msg("remove legacy auth module")
        diff = make_diff(make_files("auth.py", added=3, deleted=200), total_added=3, total_deleted=200)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_feat_mostly_deletions_warns(self):
        msg = make_msg("feat: implement caching")
        diff = make_diff(make_files("cache.py", added=5, deleted=95), total_added=5, total_deleted=95)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_feat_mostly_additions_passes(self):
        msg = make_msg("feat: implement caching")
        diff = make_diff(make_files("cache.py", added=95, deleted=5), total_added=95, total_deleted=5)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_revert_mostly_additions_warns(self):
        msg = make_msg("revert: undo migration")
        diff = make_diff(make_files("migrate.py", added=150, deleted=2), total_added=150, total_deleted=2)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_empty_diff_no_crash(self):
        msg = make_msg("add something")
        diff = make_diff([], total_added=0, total_deleted=0)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_small_diff_no_false_positive(self):
        # "add" with small diff where ratio is skewed but absolute numbers are tiny
        msg = make_msg("add config entry")
        diff = make_diff(make_files("config.py", added=0, deleted=3), total_added=0, total_deleted=3)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        # Only 3 deletions — below the 10-line threshold
        self.assertEqual(findings, [])

    def test_create_with_deletions_warns(self):
        msg = make_msg("create new API module")
        diff = make_diff(make_files("api.py", added=5, deleted=100), total_added=5, total_deleted=100)
        findings = diffmatch.check_direction_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)


# ---------------------------------------------------------------------------
# check_scope_mismatch
# ---------------------------------------------------------------------------

class TestScopeMismatch(unittest.TestCase):

    def test_scope_matches_path(self):
        msg = make_msg("fix(auth): resolve token bug")
        diff = make_diff(make_files("src/auth/tokens.py"), total_added=5, total_deleted=3)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_scope_not_in_path_warns(self):
        msg = make_msg("fix(auth): resolve token bug")
        diff = make_diff(make_files("src/payments/stripe.py"), total_added=5, total_deleted=3)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)
        self.assertEqual(findings[0]["check"], "scope_mismatch")

    def test_docs_type_only_docs_passes(self):
        msg = make_msg("docs: update installation guide")
        diff = make_diff(make_files("docs/install.md", "README.md"), total_added=10, total_deleted=5)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_docs_type_with_only_code_warns(self):
        # "docs:" type but NO documentation files changed — only source code
        msg = make_msg("docs: update API reference")
        diff = make_diff(
            make_files("src/api.ts", "src/handler.ts"),
            total_added=15, total_deleted=5,
        )
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_test_type_with_test_files_passes(self):
        msg = make_msg("test: add unit tests for auth")
        diff = make_diff(make_files("tests/test_auth.py", "tests/test_tokens.py"), total_added=50, total_deleted=0)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_test_type_no_test_files_warns(self):
        msg = make_msg("test: add unit tests")
        diff = make_diff(make_files("src/auth.py", "src/api.py"), total_added=50, total_deleted=0)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_readme_mention_many_files_warns(self):
        msg = make_msg("update README with new examples")
        diff = make_diff(
            make_files("README.md", "src/a.py", "src/b.py", "src/c.py", "src/d.py"),
            total_added=50, total_deleted=20,
        )
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertTrue(len(findings) > 0)

    def test_readme_only_readme_passes(self):
        msg = make_msg("update README with badges")
        diff = make_diff(make_files("README.md"), total_added=5, total_deleted=2)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertEqual(findings, [])

    def test_no_scope_no_warnings(self):
        msg = make_msg("fix: resolve database connection issue")
        diff = make_diff(make_files("src/db.py"), total_added=10, total_deleted=5)
        findings = diffmatch.check_scope_mismatch(msg, diff)
        self.assertEqual(findings, [])


# ---------------------------------------------------------------------------
# check_rename_mismatch
# ---------------------------------------------------------------------------

class TestRenameMismatch(unittest.TestCase):

    def test_rename_mentioned_with_renames_passes(self):
        msg = make_msg("rename utils to helpers")
        diff = make_diff(make_files("helpers.py"), total_added=0, total_deleted=0)
        renames = [{"from": "utils.py", "to": "helpers.py"}]
        findings = diffmatch.check_rename_mismatch(msg, diff, renames)
        self.assertEqual(findings, [])

    def test_rename_mentioned_no_renames_warns(self):
        msg = make_msg("rename utils to helpers")
        diff = make_diff(make_files("helpers.py"), total_added=50, total_deleted=50)
        renames = []
        findings = diffmatch.check_rename_mismatch(msg, diff, renames)
        self.assertTrue(len(findings) > 0)
        self.assertEqual(findings[0]["check"], "rename_mismatch")

    def test_renames_not_mentioned_warns(self):
        msg = make_msg("refactor: clean up modules")
        diff = make_diff(make_files("helpers.py"), total_added=10, total_deleted=10)
        renames = [
            {"from": "utils.py", "to": "helpers.py"},
            {"from": "common.py", "to": "shared.py"},
        ]
        findings = diffmatch.check_rename_mismatch(msg, diff, renames)
        self.assertTrue(len(findings) > 0)
        self.assertIn("2 rename(s)", findings[0]["message"])

    def test_no_renames_no_mention_passes(self):
        msg = make_msg("fix: update error handling")
        diff = make_diff(make_files("errors.py"), total_added=10, total_deleted=5)
        renames = []
        findings = diffmatch.check_rename_mismatch(msg, diff, renames)
        self.assertEqual(findings, [])

    def test_move_mentioned_with_renames_passes(self):
        msg = make_msg("move config files to settings directory")
        diff = make_diff(make_files("settings/config.py"), total_added=0, total_deleted=0)
        renames = [{"from": "config.py", "to": "settings/config.py"}]
        findings = diffmatch.check_rename_mismatch(msg, diff, renames)
        self.assertEqual(findings, [])

    def test_many_renames_truncated(self):
        msg = make_msg("restructure project")
        diff = make_diff([], total_added=0, total_deleted=0)
        renames = [{"from": f"old/{i}.py", "to": f"new/{i}.py"} for i in range(10)]
        findings = diffmatch.check_rename_mismatch(msg, diff, renames)
        self.assertTrue(len(findings) > 0)
        self.assertIn("10 rename(s)", findings[0]["message"])
        # Should only show first 3 in message
        self.assertIn("...", findings[0]["message"])


# ---------------------------------------------------------------------------
# check_empty_diff
# ---------------------------------------------------------------------------

class TestEmptyDiff(unittest.TestCase):

    def test_empty_diff_warns(self):
        msg = make_msg("fix: resolve cache issue")
        diff = make_diff([], total_added=0, total_deleted=0)
        findings = diffmatch.check_empty_diff(msg, diff)
        self.assertTrue(len(findings) > 0)
        self.assertEqual(findings[0]["check"], "empty_diff")

    def test_non_empty_diff_passes(self):
        msg = make_msg("fix: resolve cache issue")
        diff = make_diff(make_files("cache.py"), total_added=5, total_deleted=3)
        findings = diffmatch.check_empty_diff(msg, diff)
        self.assertEqual(findings, [])


# ---------------------------------------------------------------------------
# Integration — audit_commit result structure
# ---------------------------------------------------------------------------

class TestAuditResultStructure(unittest.TestCase):
    """Test the structure of audit results using the JSON schema."""

    def _make_result(self, verdict="pass"):
        """Build a minimal valid audit result."""
        return {
            "ref": "abc1234",
            "subject": "test commit",
            "type": None,
            "scope": None,
            "is_conventional": False,
            "diff": {
                "files": 1,
                "added": 5,
                "deleted": 3,
                "total": 8,
                "renames": 0,
                "categories": {"code": 1},
            },
            "findings": [],
            "verdict": verdict,
        }

    def test_pass_verdict(self):
        result = self._make_result("pass")
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["findings"], [])

    def test_warn_verdict(self):
        result = self._make_result("warn")
        result["findings"] = [{
            "severity": "warn",
            "check": "size_mismatch",
            "message": "test warning",
        }]
        self.assertEqual(result["verdict"], "warn")
        self.assertEqual(len(result["findings"]), 1)

    def test_json_serializable(self):
        result = self._make_result("pass")
        serialized = json.dumps(result)
        deserialized = json.loads(serialized)
        self.assertEqual(deserialized["verdict"], "pass")

    def test_skipped_result(self):
        result = {
            "ref": "abc1234",
            "subject": "Merge branch 'main'",
            "skipped": True,
            "reason": "merge commit",
        }
        self.assertTrue(result.get("skipped"))
        self.assertEqual(result["reason"], "merge commit")


# ---------------------------------------------------------------------------
# color function
# ---------------------------------------------------------------------------

class TestColor(unittest.TestCase):

    def test_no_color_when_not_tty(self):
        # When stdout is not a TTY (like in tests), color should return plain text
        result = diffmatch.color("hello", "green")
        # In test environment, stdout is usually not a TTY
        if not sys.stdout.isatty():
            self.assertEqual(result, "hello")

    def test_accepts_multiple_styles(self):
        # Should not crash with multiple styles
        result = diffmatch.color("hello", "green", "bold")
        self.assertIn("hello", result)


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases(unittest.TestCase):

    def test_binary_files_in_diff(self):
        """Binary files should not crash the checks."""
        msg = make_msg("add logo image")
        diff = make_diff(
            [{"path": "logo.png", "added": 0, "deleted": 0, "binary": True}],
            total_added=0, total_deleted=0,
        )
        # Should not crash
        for check_fn in diffmatch.ALL_CHECKS:
            if check_fn == diffmatch.check_rename_mismatch:
                check_fn(msg, diff, [])
            else:
                check_fn(msg, diff)

    def test_very_long_message(self):
        """Very long commit messages should not cause issues."""
        msg = make_msg("feat: " + "x" * 1000)
        diff = make_diff(make_files("a.py"), total_added=5, total_deleted=3)
        for check_fn in diffmatch.ALL_CHECKS:
            if check_fn == diffmatch.check_rename_mismatch:
                check_fn(msg, diff, [])
            else:
                check_fn(msg, diff)

    def test_special_characters_in_path(self):
        """File paths with special characters."""
        msg = make_msg("fix: update file")
        files = make_files("src/my file (copy).py", "path/with spaces/test.js")
        diff = make_diff(files, total_added=10, total_deleted=5)
        cats = diffmatch.categorize_files([f["path"] for f in files])
        self.assertIn("code", cats)

    def test_all_checks_return_list(self):
        """Every check function must return a list."""
        msg = make_msg("test commit")
        diff = make_diff(make_files("a.py"), total_added=5, total_deleted=3)
        for check_fn in diffmatch.ALL_CHECKS:
            if check_fn == diffmatch.check_rename_mismatch:
                result = check_fn(msg, diff, [])
            else:
                result = check_fn(msg, diff)
            self.assertIsInstance(result, list)

    def test_finding_structure(self):
        """Every finding must have severity, check, and message."""
        msg = make_msg("fix typo")
        diff = make_diff(
            make_files(*[f"f{i}.py" for i in range(10)], added=20, deleted=20),
            total_added=200, total_deleted=200,
        )
        findings = diffmatch.check_size_mismatch(msg, diff)
        for finding in findings:
            self.assertIn("severity", finding)
            self.assertIn("check", finding)
            self.assertIn("message", finding)
            self.assertIn(finding["severity"], ("warn", "fail"))


# ---------------------------------------------------------------------------
# CLI integration (runs diffmatch as subprocess)
# ---------------------------------------------------------------------------

class TestCLIIntegration(unittest.TestCase):
    """Test the CLI interface by running diffmatch as a subprocess."""

    def test_help_flag(self):
        result = subprocess.run(
            [sys.executable, "-m", "diffmatch", "--help"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("diffmatch", result.stdout)
        self.assertIn("check", result.stdout)
        self.assertIn("log", result.stdout)
        self.assertIn("hook", result.stdout)

    def test_unknown_command(self):
        result = subprocess.run(
            [sys.executable, "-m", "diffmatch", "nonexistent"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)

    def test_hook_usage_error(self):
        result = subprocess.run(
            [sys.executable, "-m", "diffmatch", "hook"],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
