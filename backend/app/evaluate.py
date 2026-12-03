"""
WHAT THIS FILE IS FOR
  The evaluation harness: runs every case in data/eval/cases.yaml (a realistic change-request email +
  the outcomes a correct brief must contain) through the REAL pipeline on the sample carton and reports
  pass / fail per check. It measures extraction + model quality and catches regressions.

    make eval            # live model (fills data/llm_cache for offline runs)
    make eval-offline    # cached replies only, no network
    make eval-artworks   # 15 real-world artworks, 16 cases, tuned against (data/eval/artworks/cases.yaml)
    make eval-heldout    # 18 held-out cases, never tuned on: the honest accuracy figure
    cd backend && ../.venv/bin/python -m app.evaluate --case informal -v
  A suite file names a default `artwork` (+ optional `sheet`); any case may override both.

WHERE IT SITS IN THE WORKFLOW
  cases.yaml -> for each email: extract + vision.enrich (cached) -> email_parser.parse_email ->
  locator.locate -> ripple.ripple -> conflicts.reconcile -> (every question answered with its default)
  -> assemble.assemble -> verify.verify -> checks -> report. Same stages the agent (graph.py) runs.

ON THE FRONTEND
  Nothing. Terminal report; exit code 1 if any check fails (usable in CI).

Owner: Tanmay.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import logging
import sys
from dataclasses import dataclass, field
from typing import Any

import yaml

from . import config
from .llm import gateway
from .models import ArtworkElement, BriefRow, Conflict, EmailChange
from .pipeline import assemble as assemble_mod
from .pipeline import conflicts as conflicts_mod
from .pipeline import email_parser, locator, ripple, sheet, verify, vision
from .pipeline.extract import extract

CASES = config.DATA_DIR / "eval" / "cases.yaml"
_loaded: dict[str, list[ArtworkElement]] = {}       # artwork path -> extracted + vision-enriched elements


def load_artwork(path: str) -> list[ArtworkElement]:
    """Extraction + vision pass, once per artwork per run (both are also disk-cached)."""
    if path not in _loaded:
        pdf = config.ROOT / path
        _loaded[path] = [ArtworkElement(**e) for e in vision.enrich(extract(pdf), pdf)["elements"]]
    return _loaded[path]


@dataclass
class Result:
    case: str
    checks: list[tuple[str, bool]] = field(default_factory=list)
    error: str = ""
    changes: list[EmailChange] = field(default_factory=list)
    rows: list[BriefRow] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.error and all(ok for _, ok in self.checks)


def _has(value: str | None, needle: str) -> bool:
    return needle.lower() in (value or "").lower()


def _row_matches(r: BriefRow, spec: dict[str, Any]) -> bool:
    checks = {"element": r.element, "current": r.current_value, "new": r.new_value, "location": r.location}
    for key, text in checks.items():
        if key in spec and not _has(text, str(spec[key])):
            return False
    if "not_new" in spec and _has(r.new_value, str(spec["not_new"])):
        return False
    return "origin" not in spec or r.origin == spec["origin"]


def _change_matches(c: EmailChange, spec: dict[str, Any]) -> bool:
    if "theme" in spec and c.theme != spec["theme"]:
        return False
    if "action" in spec and c.action != spec["action"]:
        return False
    if "old" in spec and not _has(c.old_value, str(spec["old"])):
        return False
    return "new" not in spec or _has(c.new_value, str(spec["new"]))


def run_case(case: dict[str, Any], elements: list[ArtworkElement], sheet_data: dict[str, Any]) -> Result:
    res = Result(case=case["id"])
    try:
        _, changes = email_parser.parse_email(case["email"])
        locs = locator.locate(changes, elements)
        implied = ripple.ripple(changes, locs, elements)
        ks, qs = conflicts_mod.reconcile(changes, locs, implied, elements, sheet_data, {}, case["email"])
        defaults = {q.id: q.default for q in qs}
        answers = {**defaults, **{k.id: k.default_option for k in ks}}
        implied = ripple.ripple(changes, locs, elements, answers=answers)          # as the agent does after answers
        rows, _ = assemble_mod.assemble(changes, locs, implied, ks, answers, elements, defaults)
        rows = verify.verify(rows, elements)
    except (gateway.LLMUnavailable, gateway.LLMBadOutput) as exc:
        res.error = f"model unavailable: {exc}"
        return res
    except Exception as exc:                                           # pipeline crash = failed case, keep going
        res.error = f"crash: {type(exc).__name__}: {exc}"
        return res
    res.changes, res.rows, res.conflicts = changes, rows, ks

    exp: dict[str, Any] = case.get("expect", {})
    if "changes" in exp:
        res.checks.append((f"{exp['changes']} change(s) parsed (got {len(changes)})", len(changes) == exp["changes"]))
    for spec in exp.get("change", []):
        res.checks.append((f"change {spec}", any(_change_matches(c, spec) for c in changes)))
    for spec in exp.get("row", []):
        res.checks.append((f"row {spec}", any(_row_matches(r, spec) for r in rows)))
    for spec in exp.get("no_row", []):
        res.checks.append((f"no row {spec}", not any(_row_matches(r, spec) for r in rows)))
    for kind in exp.get("conflict", []):
        res.checks.append((f"conflict {kind}", any(k.kind == kind for k in ks)))
    for kind in exp.get("no_conflict", []):
        res.checks.append((f"no conflict {kind}", not any(k.kind == kind for k in ks)))
    if "max_rows" in exp:
        res.checks.append((f"<= {exp['max_rows']} rows (got {len(rows)})", len(rows) <= exp["max_rows"]))
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the BriefForge evaluation set.")
    ap.add_argument("--case", action="append", help="run only these case ids")
    ap.add_argument("-v", "--verbose", action="store_true", help="print parsed changes and brief rows per case")
    ap.add_argument("--suite", default=str(CASES), help="cases file (default: data/eval/cases.yaml)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="  [%(name)s] %(message)s")
    spec = yaml.safe_load(Path(args.suite).read_text())

    results: list[Result] = []
    for case in spec["cases"]:
        if args.case and case["id"] not in args.case:
            continue
        art, sh = case.get("artwork", spec.get("artwork")), case.get("sheet", spec.get("sheet"))
        try:
            elements = load_artwork(art)
        except Exception as exc:                                       # a crash on an artwork is a result too
            res = Result(case=case["id"], error=f"extraction failed: {type(exc).__name__}: {exc}")
        else:
            sheet_data = sheet.read_sheet(config.ROOT / sh) if sh else {}
            res = run_case(case, elements, sheet_data)
        results.append(res)
        status = "PASS" if res.passed else "FAIL"
        n_ok = sum(ok for _, ok in res.checks)
        print(f"{status}  {res.case:<16} {n_ok}/{len(res.checks)} checks" + (f"  ({res.error})" if res.error else ""))
        for label, ok in res.checks:
            if not ok:
                print(f"        ✗ {label}")
        if args.verbose or not res.passed:
            for c in res.changes:
                print(f"        change {c.id} {c.theme}/{c.action}: {c.old_value!r} -> {c.new_value!r}")
            for r in res.rows:
                print(f"        row {r.id} [{r.origin}] {r.element[:30]} | {r.current_value[:30]} -> {r.new_value[:40]}"
                      f" | {r.location[:28]}")
    total = sum(len(r.checks) for r in results)
    ok = sum(sum(o for _, o in r.checks) for r in results)
    print(f"\n{sum(r.passed for r in results)}/{len(results)} cases passed · {ok}/{total} checks passed")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
