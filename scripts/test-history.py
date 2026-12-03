#!/usr/bin/env python3
"""Test history of main (a-test-history): charts and the text of the issue "Tests on main" from the
report.json of the last runs of the workflow `Tests` on main. Standard library only.

Inputs:
  --runs FILE     JSON list of runs (`gh run list/view --json databaseId,number,headSha,displayTitle,
                  conclusion,createdAt,url`), any order; the newest `--limit` are shown. Repeatable:
                  the stored list (branch test-history) first, then the fresh one; later wins.
  --reports DIR   DIR/<databaseId>/report.json of each run that has one (scripts/test-report.py --json).
                  Repeatable: the first folder holding a run's report wins. Missing files are fine.
  --limit N       runs to show (default 15).
  --image-base URL  where the charts will be served from; the issue text links URL/<chart>.svg.
Outputs (--out DIR):
  tiles.svg, runs.svg, unstable.svg (only if a test was not always green), coverage.svg,
  crates.svg, goals.svg, and issue.md (the issue body, also the job summary).
  --save DIR      the window for the next run: DIR/runs.json + DIR/reports/<id>/report.json. The
                  workflow keeps it on the branch test-history, so the history does not depend on
                  artifacts, which GitHub deletes after 90 days.

A run without report.json shows as cancelled, failed without results, or unknown (artifact expired).
Every chart is a static SVG for an <img>: its colours follow the viewer's light/dark setting, bars
carry a <title> (a tooltip when the SVG is opened on its own), and states have a symbol, not only a colour.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

MARKER = "<!-- musicus-test-history -->"
W = 840
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,monospace"
STYLE = f"""<style>
svg {{ --surface:#ffffff; --border:#d1d9e0; --text:#1f2328; --text2:#59636e; --grid:#eceff2;
      --bar:#257de0; --bar-soft:#9dc8f7; --up:#257de0; --down:#ec4647;
      --good:#1a7f37; --bad:#cf222e; --warn:#9a6700; --off:#818b98;
      --cell-good:#d1f0d8; --cell-bad:#ffd8d3; --cell-warn:#fff1c5; --cell-off:#eff2f5; }}
@media (prefers-color-scheme: dark) {{
  svg {{ --surface:#151b23; --border:#3d444d; --text:#f0f6fc; --text2:#9198a1; --grid:#262c36;
        --bar:#338ced; --bar-soft:#1757ac; --up:#338ced; --down:#eb6263;
        --good:#3fb950; --bad:#f85149; --warn:#d29922; --off:#656c76;
        --cell-good:#12361d; --cell-bad:#4b1a1a; --cell-warn:#3d2e05; --cell-off:#212830; }} }}
text {{ font-family:{FONT}; fill:var(--text); }}
.t2 {{ fill:var(--text2); }} .mono {{ font-family:{MONO}; }}
</style>"""
# Result of a run: tone (colour role), chip text, description.
GLYPH = {"good": "✓", "bad": "✗", "warn": "!", "off": "–"}


# ---- data ----------------------------------------------------------------------------------------

RUN_KEYS = ("databaseId", "number", "headSha", "displayTitle", "conclusion", "createdAt", "url")


def load(runs_files: list[Path], reports: list[Path], limit: int) -> list[dict]:
    """The newest `limit` runs, oldest first, each with its report (or None).

    `runs_files`: the stored list of the branch test-history first, then the fresh one (`gh`): a
    later file wins for the same run. `reports`: folders with `<run id>/report.json`, the first
    that has a run's report wins (the stored ones, then downloaded artifacts)."""
    seen: dict[int, dict] = {}
    for runs_file in runs_files:
        if not runs_file.is_file():
            continue
        for run in json.loads(runs_file.read_text(encoding="utf-8")):
            if run.get("conclusion") == "skipped":
                continue
            seen[int(run["databaseId"])] = {k: run[k] for k in RUN_KEYS if k in run}
    runs = sorted(seen.values(), key=lambda r: (r.get("createdAt", ""), int(r["databaseId"])))[-limit:]
    for run in runs:
        run["report"] = None
        for folder in reports:
            try:
                run["report"] = json.loads((folder / str(run["databaseId"]) / "report.json").read_text(encoding="utf-8"))
                break
            except (OSError, ValueError):
                continue
        run["sha"] = (run.get("headSha") or "")[:7]
        run["pr"] = pr_of(run.get("displayTitle", ""))
    return runs


def save(runs: list[dict], store: Path) -> None:
    """The window as the next run's input: store/runs.json and store/reports/<id>/report.json.
    Kept on the branch test-history, so the history outlives the artifacts (90 days)."""
    store.mkdir(parents=True, exist_ok=True)
    (store / "runs.json").write_text(json.dumps([{k: r[k] for k in RUN_KEYS if k in r} for r in runs], indent=1) + "\n",
                                     encoding="utf-8")
    for r in runs:
        if r["report"]:
            d = store / "reports" / str(r["databaseId"])
            d.mkdir(parents=True, exist_ok=True)
            (d / "report.json").write_text(json.dumps(r["report"], sort_keys=True) + "\n", encoding="utf-8")


def pr_of(title: str) -> str:
    """`Merge pull request #33 from …` or `Title (#33)` -> `#33`."""
    m = re.match(r"Merge pull request #(\d+)", title) or re.search(r"\(#(\d+)\)\s*$", title)
    return f"#{m.group(1)}" if m else ""


def total(report: dict) -> int:
    return sum(report["counts"].values())


def result(run: dict) -> tuple[str, str, str]:
    """(tone, chip, description) of a run."""
    rep, conclusion = run["report"], run.get("conclusion") or ""
    if rep is None:
        if conclusion == "cancelled":
            return "off", "–", "cancelled"
        if conclusion in ("success", ""):
            return "off", "?", "no report (expired)"
        return "bad", "✗", "failed without test results"
    c = rep["counts"]
    if c.get("failed"):
        return "bad", f"✗ {c['failed']}", f"{c['failed']} failed"
    if c.get("flaky"):
        return "warn", f"! {c['flaky']}", f"{c['flaky']} flaky"
    if conclusion not in ("success", ""):
        return "bad", "✗", "failed (results missing or doctests)"
    return "good", "✓", "all passed"


def coverage_pct(rep: dict | None) -> float | None:
    cov = (rep or {}).get("coverage")
    return 100 * cov["hit"] / cov["lines"] if cov and cov.get("lines") else None


def report_format(rep: dict | None) -> int:
    return (rep or {}).get("format", 1)


def coverage_base(runs: list[dict]) -> tuple[dict | None, int]:
    """The oldest report of the window whose coverage can be compared with the newest one, and the
    number of runs it spans. Reports of another `format` measured coverage differently (format 2:
    unit and browser tests together, format 1: unit tests only), so they are not compared."""
    reported = [(i, r["report"]) for i, r in enumerate(runs) if (r["report"] or {}).get("coverage")]
    if not reported:
        return None, 0
    newest = report_format(reported[-1][1])
    i, rep = next((i, rep) for i, rep in reported if report_format(rep) == newest)
    return rep, len(runs) - i


def req_pct(rep: dict | None) -> float | None:
    req = (rep or {}).get("requirements")
    return 100 * req["tested"] / req["total"] if req and req.get("total") else None


def goal_pct(g: dict) -> float | None:
    n = sum(g.get(k, 0) for k in ("passing", "failing", "not in this run", "untested"))
    return 100 * (n - g.get("untested", 0)) / n if n else None


def test_rows(runs: list[dict]) -> list[tuple[str, list[str]]]:
    """Tests that failed or were flaky in a run of the window: id -> state per run (tone)."""
    reported = [r for r in runs if r["report"]]
    unstable = sorted({t for r in reported for t, s in r["report"].get("tests", {}).items() if s in ("failed", "flaky")})
    tone = {"passed": "good", "failed": "bad", "flaky": "warn"}
    rows = []
    for t in unstable:
        cells = [tone.get((r["report"] or {}).get("tests", {}).get(t, ""), "off") for r in runs]
        rows.append((t, cells))
    # Most trouble first.
    rows.sort(key=lambda row: (-sum(c in ("bad", "warn") for c in row[1]), row[0]))
    return rows


# ---- SVG helpers ---------------------------------------------------------------------------------

def svg(h: int, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}">{STYLE}'
            f'<rect x="0.5" y="0.5" width="{W - 1}" height="{h - 1}" rx="8" fill="var(--surface)" stroke="var(--border)"/>'
            f"{body}</svg>\n")


def head(title: str, sub: str) -> str:
    return (f'<text x="16" y="28" font-size="15" font-weight="600">{escape(title)}</text>'
            f'<text x="16" y="46" font-size="12" class="t2">{escape(sub)}</text>')


def bar(x: float, base: float, w: float, h: float, up: bool = True) -> str:
    """Path of a bar on the baseline, rounded (4 px) only at its data end."""
    if h <= 0:
        return ""
    r = min(4, h, w / 2)
    if up:
        y = base - h
        return f"M{x:.1f},{base:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f} V{base:.1f} Z"
    y = base + h
    return f"M{x:.1f},{base:.1f} V{y - r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} H{x + w - r:.1f} Q{x + w:.1f},{y:.1f} {x + w:.1f},{y - r:.1f} V{base:.1f} Z"


def nice_step(span: float) -> int:
    """A round grid step giving about three lines over `span`."""
    raw = max(span / 3, 1)
    mag = 10 ** math.floor(math.log10(raw))
    return int(next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw))


def shorten(text: str, n: int) -> str:
    """Test id cut to n characters in the middle, keeping its suite (crate) and the end of its name."""
    if len(text) <= n:
        return text
    suite = text.split("::")[0]
    if len(suite) > n // 2:
        return "…" + text[-(n - 1):]
    return f"{suite}::…" + text[-(n - len(suite) - 3):]


def signed(v: float, unit: str = "") -> str:
    return ("±0" if round(v, 1) == 0 else f"{v:+.1f}") + unit


# ---- charts --------------------------------------------------------------------------------------

def tiles(runs: list[dict]) -> str:
    reported = [r for r in runs if r["report"]]
    first, cur = reported[0]["report"], reported[-1]["report"]
    n = len(runs)
    tone, _, desc = result(runs[-1])
    last_label = {"good": "✓ passed", "warn": "! flaky", "bad": "✗ failed"}.get(tone, desc)
    streak, breaker = 0, None
    for r in reversed(runs):
        t = result(r)[0]
        if r["report"] is None and t == "off":
            continue  # cancelled or expired: neither green nor red
        if t != "good":
            breaker = r
            break
        streak += 1
    tests_delta = total(cur) - total(first)
    base, span = coverage_base(runs)
    cov, cov0 = coverage_pct(cur), coverage_pct(base) if base is not cur else None
    req, req0 = req_pct(cur), req_pct(first)
    items = [
        ("Last run on main", last_label, " · ".join(x for x in (runs[-1]["sha"], runs[-1]["pr"]) if x), tone),
        ("Tests", str(total(cur)), f"{tests_delta:+d} in {n} runs" if tests_delta else f"±0 in {n} runs", None),
        ("Line coverage", f"{cov:.1f} %" if cov is not None else "–",
         f"{signed(cov - cov0, ' pp')} in {span} runs" if cov is not None and cov0 is not None else "", None),
        ("Requirements tested", f"{req:.1f} %" if req is not None else "–",
         f"{cur['requirements']['tested']} of {cur['requirements']['total']} implemented" if req is not None else "", None),
        ("Green streak", f"{streak} run{'s' if streak != 1 else ''}",
         f"since {result(breaker)[1].split(' ')[0]} at {breaker['sha']}" if breaker else f"every run of the {n}", None),
    ]
    tw = (W - 32 - 4 * 12) / 5
    body = ""
    for k, (label, value, sub, t) in enumerate(items):
        x = 16 + k * (tw + 12)
        fill = f"var(--{t})" if t else "var(--text)"
        body += (f'<text x="{x:.1f}" y="34" font-size="12" class="t2">{escape(label)}</text>'
                 f'<text x="{x:.1f}" y="66" font-size="26" font-weight="600" style="fill:{fill}">{escape(value)}</text>'
                 f'<text x="{x:.1f}" y="88" font-size="12" class="t2">{escape(sub)}</text>')
        if k:
            body += f'<line x1="{x - 6:.1f}" y1="20" x2="{x - 6:.1f}" y2="92" stroke="var(--grid)"/>'
    return svg(108, body)


def runs_chart(runs: list[dict]) -> str:
    h, top, base, left, right = 300, 64, 200, 48, 16
    slot = (W - left - right) / len(runs)
    bw = min(slot * 0.56, 40)
    most = max((total(r["report"]) for r in runs if r["report"]), default=1)
    step = nice_step(most)
    ymax = step * math.ceil(most / step)
    sc = (base - top) / ymax
    body = head("Tests per run", "Bar = number of tests · below: result of the run · oldest left")
    for v in range(0, ymax + 1, step):
        y = base - v * sc
        body += (f'<line x1="{left}" y1="{y:.1f}" x2="{W - right}" y2="{y:.1f}" stroke="var(--grid)"/>'
                 f'<text x="{left - 8}" y="{y + 4:.1f}" font-size="11" text-anchor="end" class="t2">{v}</text>')
    for i, r in enumerate(runs):
        cx = left + slot * (i + 0.5)
        tone, chip, desc = result(r)
        n = total(r["report"]) if r["report"] else None
        title = f"{r['sha']} {r['pr']}: " + (f"{n} tests, {desc}" if n is not None else desc)
        body += f"<g><title>{escape(title)}</title>"
        body += f'<rect x="{cx - slot / 2:.1f}" y="{top}" width="{slot:.1f}" height="{h - top - 8}" fill="transparent"/>'
        if n is None:
            body += (f'<rect x="{cx - bw / 2:.1f}" y="{base - 24}" width="{bw:.1f}" height="24" rx="4" fill="none" '
                     f'stroke="var(--off)" stroke-dasharray="3 3"/>')
        else:
            body += f'<path d="{bar(cx - bw / 2, base, bw, n * sc)}" fill="var(--bar)"/>'
            if i == len(runs) - 1:
                body += (f'<text x="{cx:.1f}" y="{base - n * sc - 6:.1f}" font-size="11" font-weight="600" '
                         f'text-anchor="middle">{n}</text>')
        cw = max(30, 8 + 7 * len(chip))
        body += (f'<rect x="{cx - cw / 2:.1f}" y="{base + 10}" width="{cw}" height="20" rx="10" fill="var(--cell-{tone})"/>'
                 f'<text x="{cx:.1f}" y="{base + 24}" font-size="11" font-weight="600" text-anchor="middle" '
                 f'style="fill:var(--{tone})">{escape(chip)}</text>'
                 f'<text x="{cx:.1f}" y="{base + 48}" font-size="10" text-anchor="middle" class="mono t2">{escape(r["sha"])}</text>'
                 f'<text x="{cx:.1f}" y="{base + 62}" font-size="10" text-anchor="middle" class="t2">{escape(r["pr"])}</text></g>')
    body += (f'<text x="{W - 16}" y="{h - 12}" font-size="11" text-anchor="end" class="t2">'
             "✓ all passed   ✗ n failed   ! n flaky   – cancelled   ? no report</text>")
    return svg(h, body)


def unstable_chart(runs: list[dict], rows: list[tuple[str, list[str]]], limit: int = 30) -> str:
    shown = rows[:limit]
    cell, gap, left, top = 20, 3, 330, 62
    h = top + len(shown) * (cell + gap) + (34 if len(rows) > limit else 12)
    body = head(f"Not always green ({len(rows)} test{'s' if len(rows) != 1 else ''})",
                "One square per run, oldest left · ✓ passed  ✗ failed  ! flaky (passed on the retry)  – not run")
    for k, (name, cells) in enumerate(shown):
        y = top + k * (cell + gap)
        body += (f'<g><title>{escape(name)}</title><text x="{left - 12}" y="{y + 14}" font-size="11" '
                 f'text-anchor="end" class="mono">{escape(shorten(name, 45))}</text></g>')
        for i, (r, tone) in enumerate(zip(runs, cells)):
            x = left + i * (cell + gap)
            body += (f'<g><title>{escape(r["sha"])}: {GLYPH[tone]}</title><rect x="{x}" y="{y}" width="{cell}" '
                     f'height="{cell}" rx="4" fill="var(--cell-{tone})"/><text x="{x + cell / 2}" y="{y + 14}" '
                     f'font-size="11" font-weight="600" text-anchor="middle" style="fill:var(--{tone})">{GLYPH[tone]}</text></g>')
        x = left + len(runs) * (cell + gap) + 10
        body += (f'<text x="{x}" y="{y + 14}" font-size="11" class="t2">{cells.count("bad")} failed · '
                 f'{cells.count("warn")} flaky</text>')
    if len(rows) > limit:
        body += (f'<text x="16" y="{h - 14}" font-size="11" class="t2">… and {len(rows) - limit} more '
                 "(the issue text lists the failing ones)</text>")
    return svg(h, body)


def coverage_chart(runs: list[dict]) -> str:
    h, top, mid, left, right = 230, 64, 140, 48, 16
    slot = (W - left - right) / len(runs)
    bw = min(slot * 0.56, 40)
    deltas: list[float | None] = []
    changed: list[bool] = []  # coverage measured differently from the run before (report format)
    prev, prev_format = None, None
    for r in runs:
        pct = coverage_pct(r["report"])
        same = prev_format is None or report_format(r["report"]) == prev_format
        deltas.append(round(pct - prev, 1) if pct is not None and prev is not None and same else None)
        changed.append(pct is not None and prev is not None and not same)
        if pct is not None:
            prev, prev_format = pct, report_format(r["report"])
    biggest = max((abs(d) for d in deltas if d is not None), default=0)
    limit = max(0.5, math.ceil(biggest * 2) / 2)
    sc = 55 / limit
    body = head(f"Line coverage {prev:.1f} %: change per run" if prev is not None else "Line coverage: change per run",
                "Percentage points against the run before · up = more lines covered")
    for v in (-limit, limit):
        y = mid - v * sc
        body += (f'<line x1="{left}" y1="{y:.1f}" x2="{W - right}" y2="{y:.1f}" stroke="var(--grid)"/>'
                 f'<text x="{left - 8}" y="{y + 4:.1f}" font-size="11" text-anchor="end" class="t2">{v:+.1f}</text>')
    for i, (r, d) in enumerate(zip(runs, deltas)):
        cx = left + slot * (i + 0.5)
        x = cx - bw / 2
        pct = coverage_pct(r["report"])
        if pct is None:
            body += f'<text x="{cx:.1f}" y="{mid + 16}" font-size="11" text-anchor="middle" class="t2">–</text>'
        elif changed[i]:
            body += (f"<g><title>{escape(r['sha'])}: {pct:.1f} %, measured differently from here on (report format "
                     f"{report_format(r['report'])}), not compared</title><text x=\"{cx:.1f}\" y=\"{mid - 5}\" "
                     'font-size="10" text-anchor="middle" class="t2">new</text></g>')
        elif d is not None:
            t = f"<title>{escape(r['sha'])}: {pct:.1f} % ({signed(d, ' pp')})</title>"
            if d > 0:
                body += (f'<g>{t}<path d="{bar(x, mid, bw, d * sc)}" fill="var(--up)"/><text x="{cx:.1f}" '
                         f'y="{mid - d * sc - 5:.1f}" font-size="10" text-anchor="middle" class="t2">{signed(d)}</text></g>')
            elif d < 0:
                body += (f'<g>{t}<path d="{bar(x, mid, bw, -d * sc, up=False)}" fill="var(--down)"/><text x="{cx:.1f}" '
                         f'y="{mid - d * sc + 13:.1f}" font-size="10" text-anchor="middle" class="t2">{signed(d)}</text></g>')
            else:
                body += f'<g>{t}<text x="{cx:.1f}" y="{mid - 5}" font-size="10" text-anchor="middle" class="t2">±0</text></g>'
        body += f'<text x="{cx:.1f}" y="{h - 14}" font-size="10" text-anchor="middle" class="mono t2">{escape(r["sha"])}</text>'
    body += f'<line x1="{left}" y1="{mid}" x2="{W - right}" y2="{mid}" stroke="var(--text2)"/>'
    return svg(h, body)


def hbars(title: str, sub: str, rows: list[tuple[str, str, list[tuple[float, str]], float | None, str, str, str]],
          legend: list[tuple[str, str]] | None = None) -> str:
    """Horizontal bars: (label, small label, [(share 0..1, colour)], tick 0..1, value, note, tooltip)."""
    rowh = 46 if any(r[1] for r in rows) else 30
    top = 84 if legend else 62
    left, right = 250, 120
    span = W - left - right
    h = top + rowh * len(rows) + 4
    body = head(title, sub)
    if legend:
        lx = 16
        for color, label in legend:
            body += (f'<rect x="{lx}" y="58" width="12" height="12" rx="3" fill="{color}"/>'
                     f'<text x="{lx + 18}" y="68" font-size="12" class="t2">{escape(label)}</text>')
            lx += 18 + len(label) * 6.1 + 20
    for k, (label, small, segs, tick, value, note, tip) in enumerate(rows):
        y = top + k * rowh
        body += (f"<g><title>{escape(tip)}</title>"
                 f'<text x="{left - 10}" y="{y + 19 if not small else y + 13}" font-size="12" text-anchor="end">{escape(label)}</text>'
                 + (f'<text x="{left - 10}" y="{y + 28}" font-size="10" text-anchor="end" class="mono t2">{escape(small)}</text>' if small else "")
                 + f'<rect x="{left}" y="{y + 6}" width="{span}" height="18" rx="4" fill="var(--grid)"/>')
        filled = [(s, c) for s, c in segs if s > 0]
        if filled:
            fw = span * sum(s for s, _ in filled)
            body += (f'<clipPath id="c{k}"><rect x="{left}" y="{y + 6}" width="{fw:.1f}" height="18" rx="4"/></clipPath>'
                     f'<g clip-path="url(#c{k})">')
            x = left
            for j, (s, color) in enumerate(filled):
                w = span * s
                gap = 2 if j < len(filled) - 1 else 0  # surface gap between segments
                body += f'<rect x="{x:.1f}" y="{y + 6}" width="{max(w - gap, 0):.1f}" height="18" fill="{color}"/>'
                x += w
            body += "</g>"
        if value:
            if tick is not None:
                tx = left + span * tick
                body += f'<line x1="{tx:.1f}" y1="{y + 2}" x2="{tx:.1f}" y2="{y + 28}" stroke="var(--text)" stroke-width="2"/>'
            body += (f'<text x="{left + span + 10}" y="{y + 19}" font-size="12" font-weight="600">{escape(value)}</text>'
                     f'<text x="{left + span + 58}" y="{y + 19}" font-size="11" class="t2">{escape(note)}</text>')
        else:
            body += f'<text x="{left + 10}" y="{y + 19}" font-size="11" class="t2">{escape(note)}</text>'
        body += "</g>"
    return svg(h, body)


def crates_chart(runs: list[dict]) -> str | None:
    reported = [r["report"] for r in runs if r["report"] and r["report"].get("coverage")]
    if not reported:
        return None
    base, span = coverage_base(runs)
    now = reported[-1]["coverage"]["groups"]
    old = base["coverage"]["groups"] if base is not reported[-1] else {}
    rows = []
    for name, g in sorted(now.items(), key=lambda kv: -kv[1]["hit"] / max(kv[1]["lines"], 1)):
        pct = 100 * g["hit"] / g["lines"] if g["lines"] else 0
        o = old.get(name)
        before = 100 * o["hit"] / o["lines"] if o and o["lines"] else None
        label = f"{name} (host tests)" if name == "musicus-web" else name
        rows.append((label, "", [(pct / 100, "var(--bar)")], before / 100 if before is not None else None,
                     f"{pct:.1f} %", signed(pct - before, " pp") if before is not None else ("new" if old else ""),
                     f"{name}: {pct:.1f} % of {g['lines']} lines" + (f" ({before:.1f} % {span} runs ago)" if before is not None else "")))
    return hbars("Line coverage per part", f"Bar = now · tick = {span} runs ago" if old else "Bar = now", rows)


def goals_chart(runs: list[dict]) -> str | None:
    reported = [r["report"] for r in runs if (r["report"] or {}).get("requirements", {}).get("goals")]
    if not reported:
        return None
    now, old = reported[-1]["requirements"]["goals"], reported[0]["requirements"]["goals"]
    parts = [("passing", "var(--bar)", "test passed"), ("failing", "var(--down)", "test failed"),
             ("not in this run", "var(--bar-soft)", "tested outside this report")]
    rows = []
    for gid, g in now.items():
        n = sum(g.get(k, 0) for k in ("passing", "failing", "not in this run", "untested"))
        if not n:
            rows.append((g["title"], gid, [], None, "", f"no implemented requirements yet (goal {g['status']})",
                         f"{gid} {g['title']}: no implemented requirements"))
            continue
        tested = n - g["untested"]
        before = goal_pct(old[gid]) if gid in old and len(reported) > 1 else None
        counts = ", ".join(f"{g[k]} {label}" for k, _, label in parts if g.get(k)) or "none tested"
        rows.append((g["title"], gid, [(g.get(k, 0) / n, c) for k, c, _ in parts],
                     before / 100 if before is not None else None, f"{100 * tested / n:.0f} %", f"{tested} of {n}",
                     f"{gid} {g['title']}: {counts}, {g['untested']} without a test"))
    return hbars("Requirement test coverage per goal",
                 "Implemented and verified requirements only (proposed and accepted ones are left out)"
                 + (f" · tick = {len(runs)} runs ago" if len(reported) > 1 else ""),
                 rows, legend=[(c, label) for _, c, label in parts] + [("var(--grid)", "no test")])


# ---- issue text ----------------------------------------------------------------------------------

def issue(runs: list[dict], charts: list[str], rows: list[tuple[str, list[str]]], base: str) -> str:
    cur = runs[-1]
    rep = next((r["report"] for r in reversed(runs) if r["report"]), None)
    when = cur.get("createdAt", "")[:16].replace("T", " ")
    lines = [MARKER, f"## Tests on main: last {len(runs)} runs", "",
             f"Latest run: {when} UTC, [run {cur.get('number') or cur['databaseId']}]({cur.get('url', '')}) "
             "(its job summary has every test and the coverage per file)", ""]
    tone, _, desc = result(cur)
    alt = {
        "tiles": f"Last run: {desc}." + (f" {total(rep)} tests." if rep else "")
                 + (f" Line coverage {coverage_pct(rep):.1f} %." if coverage_pct(rep) is not None else "")
                 + (f" Requirements tested {req_pct(rep):.1f} %." if req_pct(rep) is not None else ""),
        "runs": "Tests per run and the result of each run (table below)",
        "unstable": "Tests that were not always green, one square per run",
        "coverage": "Change of line coverage per run",
        "crates": "Line coverage per crate",
        "goals": "Requirement test coverage per goal",
    }
    for name in charts:
        if name == "unstable":
            continue
        lines += [f"![{alt[name]}]({base}/{name}.svg)", ""]
        if name == "runs":
            if rows:
                lines += [f"![{alt['unstable']}]({base}/unstable.svg)", ""]
            else:
                lines += [f"Every test passed in every run of these {len(runs)}.", ""]
    failing = sorted(t for t, s in (rep or {}).get("tests", {}).items() if s == "failed")
    if failing and cur["report"]:
        lines += [f"### ❌ Failing on main now ({len(failing)})", ""] + [f"- `{t}`" for t in failing[:30]]
        lines += ([f"- … and {len(failing) - 30} more"] if len(failing) > 30 else []) + [""]
    lines += [f"<details><summary>All {len(runs)} runs as a table</summary>", "",
              "| | Commit | PR | Tests | Failed | Flaky | Coverage | Requirements | Run |",
              "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for r in reversed(runs):
        tone, chip, desc = result(r)
        icon = {"good": "✅", "bad": "❌", "warn": "⚠️", "off": "⏹"}[tone]
        p = r["report"]
        cov, req = coverage_pct(p), req_pct(p)
        cells = [icon, f"`{r['sha']}`", r["pr"],
                 str(total(p)) if p else "–", str(p["counts"].get("failed", 0)) if p else "–",
                 str(p["counts"].get("flaky", 0)) if p else "–",
                 f"{cov:.1f} %" if cov is not None else "–", f"{req:.1f} %" if req is not None else "–",
                 f"[{desc}]({r.get('url', '')})"]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "</details>", "",
              "<sub>Written by the workflow Tests after every push to main (a-test-history); "
              "edits and comments here are overwritten or not read.</sub>"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=Path, action="append", required=True)
    p.add_argument("--reports", type=Path, action="append", required=True)
    p.add_argument("--limit", type=int, default=15)
    p.add_argument("--image-base", default=".")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--save", type=Path)
    args = p.parse_args(argv)
    runs = load(args.runs, args.reports, args.limit)
    if not any(r["report"] for r in runs):
        print("no run with a report.json: nothing to show", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    rows = test_rows(runs)
    charts = {"tiles": tiles(runs), "runs": runs_chart(runs), "unstable": unstable_chart(runs, rows) if rows else None,
              "coverage": coverage_chart(runs), "crates": crates_chart(runs), "goals": goals_chart(runs)}
    written = []
    for name, text in charts.items():
        if text:
            (args.out / f"{name}.svg").write_text(text, encoding="utf-8")
            written.append(name)
    (args.out / "issue.md").write_text(issue(runs, written, rows, args.image_base.rstrip("/")), encoding="utf-8")
    if args.save:
        save(runs, args.save)
    return 0


if __name__ == "__main__":
    sys.exit(main())
