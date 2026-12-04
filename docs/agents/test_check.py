#!/usr/bin/env python3
"""Tests of docs/agents/check.py, mainly its technical-docs check (a-tech-docs-check): a copy of
check.py runs in temporary git repositories with a fake decisions.md and a fake `docs/technical`
submodule pointer (a gitlink). Run by `cargo test`
(crates/musicus-server/tests/ci_tools.rs::agent_docs_check_unit_tests) or directly."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("agent_docs_check", HERE / "check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

DECISIONS = """# Design decisions

Intro: what the fields mean.

### d-one
- Decision: one.
- Why: because.

### a-two
- Decision: two.

## A group

Group intro.

### a-three
- Decision: three.
"""
CODE_MAP = "# Code map\n\n| File | Purpose |\n| --- | --- |\n| `AGENTS.md` | rules |\n| `docs/agents/check.py` | checker |\n"
SHA1, SHA2 = "1" * 40, "2" * 40


class Repo:
    """`main` with check.py, a code map, decisions.md and a `docs/technical` gitlink; work happens on
    the branch `topic`."""

    def __init__(self, root: Path):
        self.root = root
        self.git("init", "-q", "-b", "main")
        (root / "docs/agents").mkdir(parents=True)
        shutil.copy(HERE / "check.py", root / "docs/agents/check.py")
        self.write({"AGENTS.md": "agents\n", "docs/agents/code-map.md": CODE_MAP,
                    "docs/agents/decisions.md": DECISIONS})
        self.pointer(SHA1)
        self.commit("base")
        self.git("switch", "-q", "-c", "topic")

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in ("AGENT_DOCS_UNCHANGED", "GITHUB_ACTIONS")}
        env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        env.update(extra)
        return env

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True,
                              env=self.env()).stdout

    def write(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            self.git("add", name)

    def edit_decisions(self, old: str, new: str) -> None:
        path = self.root / "docs/agents/decisions.md"
        text = path.read_text()
        assert old in text, old
        self.write({"docs/agents/decisions.md": text.replace(old, new, 1)})

    def pointer(self, sha: str) -> None:
        self.git("update-index", "--add", "--cacheinfo", f"160000,{sha},docs/technical")

    def commit(self, msg: str) -> None:
        self.git("commit", "-q", "-m", msg)

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "docs/agents/check.py", *args], cwd=self.root,
                              capture_output=True, text=True, env=self.env(**env))


class TechDocsCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Repo(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def since(self, **env: str) -> subprocess.CompletedProcess:
        self.repo.commit("change")
        return self.repo.run("--since", "main", **env)

    def assertReminds(self, r, *ids: str):
        # A reminder never fails the check.
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REMINDER: decisions changed without a docs/technical update: " + ", ".join(ids) + ".",
                      r.stdout)
        self.assertNotIn("::warning", r.stdout)

    def assertOk(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("REMINDER", r.stdout)

    def test_decision_changed_without_pointer_reminds(self):
        self.repo.edit_decisions("- Decision: two.", "- Decision: two, changed.")
        self.assertReminds(self.since(), "a-two")

    def test_whitespace_only_change_counts(self):
        self.repo.edit_decisions("- Decision: three.", "- Decision:  three.")
        self.assertReminds(self.since(), "a-three")

    def test_decision_changed_with_pointer_ok(self):
        self.repo.edit_decisions("- Decision: two.", "- Decision: two, changed.")
        self.repo.pointer(SHA2)
        self.assertOk(self.since())

    def test_github_actions_gets_a_warning_annotation(self):
        self.repo.edit_decisions("- Decision: two.", "- Decision: two, changed.")
        r = self.since(GITHUB_ACTIONS="true")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("::warning title=Check the technical docs::decisions changed without a docs/technical"
                      " update: a-two.", r.stdout)

    def test_decisions_unchanged_ok(self):
        self.repo.write({"docs/agents/code-map.md": CODE_MAP + "\nMore text.\n"})
        self.assertOk(self.since())

    def test_intro_and_group_intro_changes_ok(self):
        # Text outside every `### <id>` section (file intro, `##` group intro) is no decision.
        self.repo.edit_decisions("Intro: what the fields mean.", "Intro: what the fields mean, reworded.")
        self.repo.edit_decisions("Group intro.", "Group intro, reworded.")
        self.repo.edit_decisions("## A group", "## A renamed group")
        self.assertOk(self.since())

    def test_blank_lines_only_ok(self):
        self.repo.edit_decisions("- Why: because.\n", "- Why: because.\n\n")
        self.assertOk(self.since())

    def test_added_decision_names_only_itself(self):
        self.repo.edit_decisions("- Decision: three.\n", "- Decision: three.\n\n### a-four\n- Decision: four.\n")
        self.assertReminds(self.since(), "a-four")

    def test_removed_decision(self):
        self.repo.edit_decisions("### a-two\n- Decision: two.\n\n", "")
        self.assertReminds(self.since(), "a-two")

    def test_renamed_decision_names_both(self):
        self.repo.edit_decisions("### d-one", "### d-uno")
        self.assertReminds(self.since(), "d-one", "d-uno")

    def test_several_decisions(self):
        self.repo.edit_decisions("- Decision: one.", "- Decision: one!")
        self.repo.edit_decisions("- Decision: three.", "- Decision: three!")
        self.assertReminds(self.since(), "a-three", "d-one")

    def test_staged(self):
        self.repo.edit_decisions("- Decision: two.", "- Decision: two, changed.")
        self.assertReminds(self.repo.run("--staged"), "a-two")
        self.repo.pointer(SHA2)
        self.assertOk(self.repo.run("--staged"))

    def test_without_since_or_staged_not_checked(self):
        self.repo.edit_decisions("- Decision: two.", "- Decision: two, changed.")
        self.repo.commit("change")
        self.assertOk(self.repo.run())


class Parsing(unittest.TestCase):
    def test_owners(self):
        owners = check.decision_owners(DECISIONS)
        lines = DECISIONS.splitlines()
        self.assertEqual(owners[lines.index("Intro: what the fields mean.")], None)
        self.assertEqual(owners[lines.index("### d-one")], "d-one")
        self.assertEqual(owners[lines.index("- Decision: two.")], "a-two")
        self.assertEqual(owners[lines.index("Group intro.")], None)
        self.assertEqual(owners[lines.index("- Decision: three.")], "a-three")


if __name__ == "__main__":
    unittest.main()
