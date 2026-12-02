"""
WHAT THIS FILE IS FOR
  A terminal demo of the full pipeline on any artwork + email (the bundled Dancing Fish sample by
  default): runs the agent, prints live progress, answers every question with its default, and
  prints the resulting revision brief (six columns) and the Do-Not-Change list. Optionally accepts
  every row and finalises. It is the quickest way to reproduce BriefForge's output without the UI.

    make demo                                   # sample, live LLM (or cache)
    make demo-offline                           # sample, cached LLM replies only, no network
    cd backend && ../.venv/bin/python -m app.demo --pdf my.pdf --email my_email.txt [--finalize]

WHERE IT SITS IN THE WORKFLOW
  CLI -> graph.create_session / create_sample_session -> graph.stream_events (until needs_input)
      -> graph.submit_answers({}) (= defaults) -> graph.stream_events (until rows_ready)
      -> print rows / do_not_change -> optional decide_row(accepted) + finalize
  Uses the same session interface as the HTTP routes, so what it prints is what the UI shows.

ON THE FRONTEND
  Nothing; this is the command-line equivalent of Upload -> Check -> Review.

Owner: Tanmay.
"""
from __future__ import annotations

import argparse
import logging
import shutil
import textwrap
from pathlib import Path
from typing import Any

from . import graph

WIDTHS = (4, 26, 30, 34, 24)   # id, element, current, new, location


def _cell(text: str, width: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _print_brief(rows: list[dict[str, Any]]) -> None:
    heads = ("#", "Element", "Current value on artwork", "New value", "Location on artwork")
    print("  ".join(h.ljust(w) for h, w in zip(heads, WIDTHS)))
    print("  ".join("-" * w for w in WIDTHS))
    for r in rows:
        cells = (r["id"], r["element"], r["current_value"], r["new_value"], r["location"])
        print("  ".join(_cell(c, w).ljust(w) for c, w in zip(cells, WIDTHS)))
        badge = {"requested": "Requested", "implied": "Implied (rule)", "ai_suggested": "AI-suggested",
                 "from_answer": "From your answer", "manual": "Manual"}.get(r["origin"], r["origin"])
        print(textwrap.indent(textwrap.fill(f"why: {r['reason']}  ·  source: {r['source']}  ·  {badge}, "
                                            f"confidence {r['confidence']:.2f}", 110), " " * 6))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run BriefForge end to end in the terminal.")
    ap.add_argument("--pdf", type=Path, help="artwork PDF (default: bundled sample)")
    ap.add_argument("--email", type=Path, help="text file with the change-request email")
    ap.add_argument("--sheet", type=Path, help="optional content sheet XLSX")
    ap.add_argument("--finalize", action="store_true", help="accept every row and finalise the brief")
    ap.add_argument("-v", "--verbose", action="store_true", help="show pipeline log messages")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.ERROR, format="  [%(name)s] %(message)s")

    if args.pdf or args.email:
        if not (args.pdf and args.email):
            ap.error("--pdf and --email go together")
        sid = graph.create_session(args.pdf, args.email.read_text(), args.sheet)
    else:
        sid = graph.create_sample_session()
    print(f"session {sid}\n")

    def run() -> dict[str, Any] | None:
        last: dict[str, Any] | None = None
        for ev in graph.stream_events(sid):
            p = ev["payload"]
            summary = ", ".join(f"{k}={len(v) if isinstance(v, (list, dict)) else v}" for k, v in p.items())
            print(f"  ▸ {ev['stage']:<12} {summary}")
            if ev["stage"] == "error":
                print(f"\n  {p['message']}")
            last = ev
        return last

    last = run()
    if last and last["stage"] == "needs_input":
        print("\n  Continuing with the default answer for every question and conflict.\n")
        graph.submit_answers(sid, {})
        last = run()
    if not last or last["stage"] != "rows_ready":
        return 1

    state = graph.get_state(sid)
    rows = state.get("rows", [])
    cols = shutil.get_terminal_size((120, 20)).columns
    print("\n" + "=" * min(cols, 128) + f"\nREVISION BRIEF — {len(rows)} rows\n" + "=" * min(cols, 128))
    _print_brief(rows)
    print("\nDO NOT CHANGE")
    for g in state.get("do_not_change", []):
        items = ", ".join(_cell(i, 40) for i in g["items"][:4]) + (" …" if len(g["items"]) > 4 else "")
        print(f"  • {g['group']} ({len(g['element_ids'])}): {items}")
    if state.get("fallbacks"):
        print(f"\nNote: demo data used for unmerged stages: {', '.join(state.get('fallbacks', []))}")

    if args.finalize:
        for r in rows:
            graph.decide_row(sid, r["id"], "accepted")
        print(f"\nFinalised: {graph.finalize(sid)}  ·  audit entries: {len(graph.audit_log(sid))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
