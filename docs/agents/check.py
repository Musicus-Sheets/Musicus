#!/usr/bin/env python3
"""Consistency checker for docs/agents (stdlib only).

    python3 docs/agents/check.py                 # structure checks
    python3 docs/agents/check.py --since REF     # + code changed since REF => docs/agents changed
                                                 # + decision in decisions.md changed => reminder to check docs/technical
    python3 docs/agents/check.py --staged        # + same for staged changes (pre-commit hook)

Escape hatches for changes that truly need no doc update:
    AGENT_DOCS_UNCHANGED="<reason>" python3 docs/agents/check.py --since REF
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs" / "agents"
REQ_JSON = REPO / "docs" / "requirements" / "requirements.json"
TECH_CHAPTERS = REPO / "docs" / "technical" / "chapters"

# Files that must appear in code-map.md.
MAPPED = [
    "Cargo.toml", "rustfmt.toml", "Dockerfile", ".dockerignore", "compose.yaml", ".env.example",
    "AGENTS.md", "CLAUDE.md", "crates/*", "scripts/*", "deploy/*", "e2e/*", ".githooks/*",
    ".github/workflows/*", "docs/agents/check.py", "docs/agents/test_check.py",
]
NOT_MAPPED = ["crates/musicus-web/public/vendor/*", "e2e/node_modules/*", "*/target/*"]
# Changes to these require a change under docs/agents/ (--since / --staged).
CODE = [
    "crates/*", "Cargo.toml", "Dockerfile", "compose.yaml", "deploy/*", "scripts/*", "e2e/*",
    ".env.example", ".dockerignore",
]
DECISIONS = "docs/agents/decisions.md"
TECH_POINTER = "docs/technical"  # the submodule; a pointer change shows as this path in `git diff --name-only`
HEADING = re.compile(r"^#{1,6}\s")
DEC_HEADING = re.compile(r"^###\s+([da]-\S+)")  # lenient: a mistyped id still names its section
REQ_ID = re.compile(r"\b(G-\d{3}|[FR]-[A-Z][A-Z0-9]*-\d{3})\b")
DEC_ID = re.compile(r"(?<![\w-])([da]-[a-z][a-z0-9]*(?:-[a-z0-9]+)+|d-[a-z0-9]+|a-[a-z][a-z0-9]+)(?![\w-])")
DEC_IGNORE = {"a-z"}
INV_ID = re.compile(r"\bINV-\d+\b")


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if line]


def git_text(*args: str) -> str:
    """Raw output (blank lines kept); "" when git fails (e.g. the file does not exist in that revision)."""
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def decision_owners(text: str) -> list[str | None]:
    """For each line of decisions.md: the decision whose `### <id>` section it belongs to, or None
    (file intro, `##` group intros). A heading line belongs to its own section."""
    owner: str | None = None
    owners: list[str | None] = []
    for line in text.splitlines():
        if HEADING.match(line):
            m = DEC_HEADING.match(line)
            owner = m.group(1) if m else None
        owners.append(owner)
    return owners


def changed_decisions(diff: str, old: str, new: str) -> list[str]:
    """Decision ids touched by a `git diff -U0` of decisions.md: removed lines are looked up in the old
    text, added lines in the new one. Blank lines are skipped: git attributes an inserted or removed
    separator line to either neighbouring section, so it would name an untouched decision."""
    old_owner, new_owner = decision_owners(old), decision_owners(new)
    old_lines, new_lines = old.splitlines(), new.splitlines()
    ids: set[str] = set()
    o = n = 0
    for line in diff.splitlines():
        h = re.match(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
        if h:
            o, n = int(h.group(1)), int(h.group(2))
            continue
        if line.startswith("-") and not line.startswith("---"):
            if 0 < o <= len(old_lines) and old_lines[o - 1].strip() and old_owner[o - 1]:
                ids.add(old_owner[o - 1])
            o += 1
        elif line.startswith("+") and not line.startswith("+++"):
            if 0 < n <= len(new_lines) and new_lines[n - 1].strip() and new_owner[n - 1]:
                ids.add(new_owner[n - 1])
            n += 1
    return sorted(ids)


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", metavar="REF", help="compare HEAD with REF (merge base)")
    ap.add_argument("--staged", action="store_true", help="check staged changes")
    args = ap.parse_args()
    errors: list[str] = []
    warnings: list[str] = []
    reminders: list[str] = []

    docs = {p: p.read_text(encoding="utf-8") for p in sorted(DOCS.glob("*.md"))}
    docs[REPO / "AGENTS.md"] = (REPO / "AGENTS.md").read_text(encoding="utf-8")

    # 1. Code map completeness and existence.
    code_map = docs.get(DOCS / "code-map.md", "")
    mapped = set(re.findall(r"^\| `([^`]+)` \|", code_map, re.M))
    files = set(git("ls-files")) | set(git("ls-files", "--others", "--exclude-standard"))
    files = {f for f in files if (REPO / f).is_file()}
    for f in sorted(files):
        if matches(f, MAPPED) and not matches(f, NOT_MAPPED) and f not in mapped:
            errors.append(f"code-map.md: `{f}` is not listed")
    for m in sorted(mapped):
        if not (REPO / m).exists():
            errors.append(f"code-map.md: `{m}` does not exist")

    # 2. Requirement IDs exist and are not deprecated.
    if REQ_JSON.exists():
        reqs = {i["id"]: i for i in json.loads(REQ_JSON.read_text(encoding="utf-8"))["items"]}
        for path, text in docs.items():
            for rid in sorted(set(REQ_ID.findall(text))):
                if rid not in reqs:
                    errors.append(f"{path.relative_to(REPO)}: unknown requirement `{rid}`")
                elif reqs[rid]["status"] == "deprecated":
                    errors.append(f"{path.relative_to(REPO)}: `{rid}` is deprecated")
    else:
        warnings.append("docs/requirements/requirements.json missing (git submodule update --init); requirement IDs not checked")

    # 3. Decisions referenced are defined; d-* exist in the technical docs.
    defined = set(re.findall(r"^### ([da]-[a-z0-9-]+)\s*$", docs.get(DOCS / "decisions.md", ""), re.M))
    for path, text in docs.items():
        for did in sorted(set(DEC_ID.findall(text)) - DEC_IGNORE):
            if did not in defined:
                errors.append(f"{path.relative_to(REPO)}: decision `{did}` is not defined in decisions.md")
    if TECH_CHAPTERS.is_dir():
        labels = set()
        for f in TECH_CHAPTERS.glob("*.typ"):
            labels |= set(re.findall(r"<([A-Za-z0-9_-]+)>", f.read_text(encoding="utf-8")))
        for did in sorted(d for d in defined if d.startswith("d-")):
            if did not in labels:
                errors.append(f"decisions.md: `{did}` has no record `<{did}>` in docs/technical (use `a-` for agent-only decisions)")
    else:
        warnings.append("docs/technical missing; d-* labels not checked")

    # 4. Invariants referenced are defined.
    inv_defined = set(re.findall(r"^\| (INV-\d+) \|", docs.get(DOCS / "overview.md", ""), re.M))
    for path, text in docs.items():
        for inv in sorted(set(INV_ID.findall(text)) - inv_defined):
            errors.append(f"{path.relative_to(REPO)}: `{inv}` is not defined in overview.md")

    # 5. Code changed => docs/agents changed.
    changed: list[str] | None = None
    if args.since:
        changed = git("diff", "--name-only", f"{args.since}...HEAD")
        base = git("merge-base", args.since, "HEAD")[0]
        dec_diff = git_text("diff", "-U0", "--no-color", "--no-ext-diff", f"{base}..HEAD", "--", DECISIONS)
        dec_old, dec_new = git_text("show", f"{base}:{DECISIONS}"), git_text("show", f"HEAD:{DECISIONS}")
    elif args.staged:
        changed = git("diff", "--cached", "--name-only")
        dec_diff = git_text("diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--", DECISIONS)
        dec_old, dec_new = git_text("show", f"HEAD:{DECISIONS}"), git_text("show", f":{DECISIONS}")
    if changed is not None:
        code = [f for f in changed if matches(f, CODE) and not matches(f, NOT_MAPPED)]
        doc = [f for f in changed if f.startswith("docs/agents/")]
        if code and not doc:
            reason = os.environ.get("AGENT_DOCS_UNCHANGED", "").strip()
            if reason:
                warnings.append(f"code changed without docs/agents update; accepted: {reason}")
            else:
                errors.append(
                    "code changed but nothing under docs/agents/ changed:\n    "
                    + "\n    ".join(code)
                    + "\n  Update the agent docs (see AGENTS.md), or set AGENT_DOCS_UNCHANGED=\"<reason>\"."
                )

        # 6. Decision added, changed or removed, docs/technical pointer not => a reminder, never a failure:
        #    not every decision changes the technical docs, but each must be checked (a-tech-docs-check).
        decisions = changed_decisions(dec_diff, dec_old, dec_new) if DECISIONS in changed else []
        if decisions and TECH_POINTER not in changed:
            reminders.append(
                f"decisions changed without a docs/technical update: {', '.join(decisions)}. Check whether the"
                " technical docs describe them (chapters by topic: docs/agents/README.md); if so, update them"
                " (own docs pull request, then the pointer; docs/agents/workflows.md)."
            )

    for w in warnings:
        print(f"warning: {w}")
    for r in reminders:
        print(f"REMINDER: {r}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            # Shown on the pull request (annotation), without failing the check.
            print(f"::warning title=Check the technical docs::{r}")
    for e in errors:
        print(f"error: {e}")
    if errors:
        print(f"\n{len(errors)} error(s). See AGENTS.md and docs/agents/README.md.")
        return 1
    print(f"ok: {len(mapped)} mapped files, docs/agents consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
