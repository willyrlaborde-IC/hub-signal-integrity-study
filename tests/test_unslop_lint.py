"""tools/unslop_lint.py: what it flags, what it leaves alone, and the --diff mode."""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import unslop_lint  # noqa: E402


def lint_text(text: str) -> list[int]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "doc.md"
        path.write_text(text, encoding="utf-8")
        return [f.rule.rule_id for f in unslop_lint.check(unslop_lint.lines_of_files([str(path)]))]


class RuleTests(unittest.TestCase):
    def test_each_rule_flags_its_pattern(self) -> None:
        cases = {
            7: "This is a crucial step.",
            8: "The table serves as the ledger.",
            9: "It is not just a poller, but a ledger.",
            13: "The poller stops — then waits.",
            18: "Done ✅",
            19: "The “ledger” is per folder.",
            20: "Let me know if it breaks.",
            23: "Run it in order to load rows.",
            26: "The ledger is the substrate of the budget.",
            31: "We leverage the raw log.",
        }
        for rule_id, text in cases.items():
            with self.subTest(rule_id=rule_id):
                self.assertEqual(set(lint_text(text + "\n")), {rule_id})

    def test_plain_prose_passes(self) -> None:
        self.assertEqual(lint_text("The poller waits one second between requests. It stops on HTTP 429.\n"), [])

    def test_code_spans_and_fences_are_not_prose(self) -> None:
        text = "Run `poll --leverage` here.\n\n```\nutilize — crucial\n```\n"
        self.assertEqual(lint_text(text), [])

    def test_hyphenated_words_and_list_items_pass(self) -> None:
        self.assertEqual(lint_text("- A git-ignored, read-only file.\n"), [])


class DiffModeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.cwd = os.getcwd()
        self.git("init", "-q")
        self.git("config", "user.email", "ci@example.com")
        self.git("config", "user.name", "ci")
        (self.repo / "doc.md").write_text("Old line — kept.\nSecond line.\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        os.chdir(self.repo)

    def tearDown(self) -> None:
        os.chdir(self.cwd)
        self._tmp.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def run_diff(self) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out):
            code = unslop_lint.main(["--diff", "HEAD"])
        return code, out.getvalue()

    def test_old_lines_are_not_checked(self) -> None:
        with (self.repo / "doc.md").open("a", encoding="utf-8") as fh:
            fh.write("A plain new line.\n")
        self.assertEqual(self.run_diff(), (0, ""))

    def test_an_added_line_is_reported_with_its_new_line_number(self) -> None:
        with (self.repo / "doc.md").open("a", encoding="utf-8") as fh:
            fh.write("A new line.\nWe utilize the ledger.\n")
        code, out = self.run_diff()
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), "doc.md:4: unslop 31 (use \"use\"): 'utilize'")

    def test_a_new_file_is_checked(self) -> None:
        (self.repo / "new.md").write_text("Additionally, it works.\n", encoding="utf-8")
        self.git("add", "new.md")
        code, out = self.run_diff()
        self.assertEqual(code, 1)
        self.assertIn("new.md:1: unslop 7", out)


if __name__ == "__main__":
    unittest.main()
