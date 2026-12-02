# BriefForge — Artwork Change-Request Copilot

> Esko AIForge Hackathon · Problem 1: Artwork Change Request to Revision Brief

A brand manager writes a change request in everyday language: *"we are moving Berry Crunch from 480 g to 600 g…"*.
The design agency needs something different: an exact list of every element on the pack that must change, where it is, what it becomes, and what must be left alone.

BriefForge reads the email and the current artwork PDF (plus an optional content sheet), works out everything that must change, **including the changes the email never mentions**, asks only the questions it cannot answer itself, and produces a six-column revision brief that a human reviews row by row before it is exported for the designer.

The core idea: **the LLM proposes, deterministic code verifies.** Locations and current values always come from the PDF itself. The model may only pick from element IDs the extractor found, and all arithmetic (ounces, servings) is done in code.

---

## Contents

1. [What it does](#what-it-does)
2. [How it works](#how-it-works)
3. [Installation](#installation)
4. [Running](#running)
5. [Project structure](#project-structure)
6. [Roadmap and progress](#roadmap-and-progress)
7. [Contributing workflow](#contributing-workflow)
8. [Further documents](#further-documents)

---

## What it does

| Requirement from the problem statement | How BriefForge handles it | Status |
|---|---|---|
| Read the email and extract every requested change | LLM parser produces atomic changes (C1…Cn); every quote is checked to be an exact substring of the email | Planned (M3) |
| Locate each affected element on the artwork | Deterministic PDF extraction plus exact/fuzzy search, all occurrences, with bounding boxes | Extraction done; locator planned (M4) |
| Find changes the email did not mention | Ripple Engine: an editable YAML rule pack, plus LLM suggestions checked against the artwork | Rules written; engine planned (M5) |
| Detect conflicts and ask the user to resolve them | Compares email, artwork and content sheet; each conflict carries evidence and a default | Planned (M6) |
| Ask follow-up questions for missing information | At most 6 questions, each with a reason and a default; skipping never blocks | Planned (M6) |
| Brief as a table: Element, Current value, New value, Location, Reason, Source | Assembler plus verifier produce exactly these six columns | Planned (M7) |
| List elements the designer must not change | Do-Not-Change list, grouped, with protected neighbours | Planned (M7) |
| Accept, edit or reject each row before finalising | Review table with per-row controls and an audit log; Finalize is blocked while rows are pending | Planned (M9) |

### What the sample case shows

The sample email asks for 5 atomic changes: net weight, oil, honey, tagline and barcode. On the real artwork, BriefForge is designed to also surface:

- **No ounce declaration on the pack.** A US net-weight statement (21.16 oz / 1 lb 5.2 oz) must be *added*.
- **Servings per container** is already inconsistent (480 g ÷ 85 g ≈ 5.6, but the pack says 8) and must be recalculated for 600 g.
- **The "NO ADDED SUGAR" badge** conflicts with a recipe that uses honey, coconut sugar and now date syrup.
- **The vegan claim:** honey isn't vegan, so swapping it for date syrup *resolves* an existing issue.
- **The content sheet disagrees with the artwork** on honey percentage (9% vs 1%), the ingredient list, sodium and carbohydrate.
- **Ingredient order and declared %** must be confirmed for date syrup, and sugar values must come from the lab.

---

## How it works

```
 Email ──┐                                       ┌── Questions / conflicts ◄─┐ (user answers)
         ▼                                       │                           │
 PDF ─► extract ─► parse_email ─► locate ─► ripple ─► reconcile ─► ask_user ─┘
         (code)      (LLM 70B)   (code+8B)  (rules+LLM)   (code)
 XLSX ─┘                                         │
                                                 ▼
                                   assemble ─► verify ─► review ◄─┐ (accept / edit / reject)
                                    (code+8B)   (code)      │      │
                                                            └──────┘ ─► finalize ─► export
```

| Stage | What it does | AI or code |
|---|---|---|
| **extract** | PyMuPDF reads every text block with its exact string, bounding box and font size. Fold lines and dieline labels identify panels (front, back, side, flaps). Printer marks are separated from artwork copy. Curved headlines are rebuilt. The barcode is detected from vector bars. | Code |
| **parse_email** | Splits the email into numbered sentences S1…Sn and extracts atomic changes as JSON | LLM (Llama 3.3 70B), post-checked by code |
| **locate** | Exact, then fuzzy, then LLM adjudication. Returns *every* occurrence; nothing found becomes a visible conflict | Code; LLM (8B) only for ties |
| **ripple** | Applies `ripple_rules.yaml` (weight, ingredient, copy, barcode rules), then asks the LLM for extra affected elements, which must cite real element IDs | Rules + LLM |
| **reconcile** | Finds value mismatches, not-found items, sheet-vs-artwork differences and claim conflicts; writes questions with defaults | Code |
| **ask_user / review** | LangGraph interrupts: the graph pauses, the UI collects answers or row decisions, the graph resumes | Human |
| **assemble + verify** | Builds the six-column rows and the Do-Not-Change list. The verifier rejects any row whose current value is not really on the artwork, and recomputes all numbers | Code |
| **export** | PDF brief for the designer, XLSX/CSV for tracking, and an annotated PNG with numbered callouts | Code |

### Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12, FastAPI, Server-Sent Events |
| Agent orchestration | LangGraph (state machine with human-in-the-loop interrupts) |
| PDF | PyMuPDF |
| Matching | RapidFuzz |
| LLM | Groq: Llama 3.3 70B (reasoning), Llama 3.1 8B (light tasks). Model IDs set in `.env` |
| Validation | Pydantic v2 |
| Persistence | SQLite (Postgres-ready via SQLAlchemy) |
| Frontend | Next.js + React + Tailwind |
| Exports | ReportLab, openpyxl, csv |

---

## Installation

### Prerequisites

- **Python 3.12.** PyMuPDF does not yet ship wheels for 3.14+; the Makefile creates a 3.12 virtualenv for you.
- **[uv](https://docs.astral.sh/uv/)** (Python package manager): `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **Node.js 20+** and npm (for the frontend, from M9 onwards)
- A **Groq API key** (free tier is enough): <https://console.groq.com/keys>

### Setup

```bash
git clone <repo-url> && cd "Esko AIForge"

# 1. Python environment + dependencies
make setup

# 2. Configuration
cp .env.example .env
#    then edit .env and set GROQ_API_KEY=...

# 3. Frontend dependencies (once the frontend exists, M9+)
cd frontend && npm install && cd ..
```

### Configuration (`.env`)

| Variable | Purpose | Default |
|---|---|---|
| `GROQ_API_KEY` | LLM provider key | (required for live runs) |
| `REASONING_MODEL` | Model for email parsing and ripple suggestions | `llama-3.3-70b-versatile` |
| `FAST_MODEL` | Model for adjudication and wording | `llama-3.1-8b-instant` |
| `DEMO_OFFLINE` | `1` replays cached LLM responses, so no network is needed | `0` |
| `CONF_HIGH`, `CONF_LOW` | Confidence thresholds for row colouring | `0.85`, `0.6` |
| `ALLOWED_ORIGIN` | CORS origin for the frontend | `http://localhost:3000` |
| `NEXT_PUBLIC_API_URL` | Backend URL used by the frontend | `http://localhost:8000` |

Never commit `.env`; it is already in `.gitignore`.

---

## Running

```bash
make backend    # FastAPI on http://localhost:8000  (health check: /health)
make frontend   # Next.js on http://localhost:3000  (M9+)
make dev        # both together
make test       # backend test suite
```

To inspect what the extractor sees on any artwork:

```bash
cd backend
../.venv/bin/python -c "
from app.pipeline.extract import extract
r = extract('../data/samples/artwork.pdf')
for e in r['elements']:
    if e['kind'] != 'dieline':
        print(e['id'], e['panel'], e['kind'], repr(e['text'][:70]))
"
```

### Sample inputs

`data/samples/` holds the hackathon inputs:

| File | What it is |
|---|---|
| `artwork.pdf` | Dancing Fish Berry Crunch granola carton, 480 g (flat dieline, one page) |
| `content_sheet.xlsx` | Optional content sheet, the third source of truth |
| `email.txt` | Product-team email, stored verbatim |

---

## Project structure

```
.
├── README.md                 ← you are here
├── ROADMAP.md                ← scope decisions and findings from the sample files
├── ASSUMPTIONS.md            ← every assumption made where the brief was ambiguous
├── Makefile                  ← setup / backend / frontend / dev / test
├── .env.example              ← configuration template (copy to .env)
├── data/
│   └── samples/              ← artwork.pdf, content_sheet.xlsx, email.txt
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py           ← FastAPI app, CORS, /health
│   │   ├── config.py         ← env vars, thresholds, data paths
│   │   ├── models.py         ← Pydantic models (elements, changes, conflicts, rows …)
│   │   ├── pipeline/
│   │   │   └── extract.py    ← PDF → elements, panels, barcode, page renders
│   │   ├── knowledge/
│   │   │   ├── units.py            ← all arithmetic: g↔oz, lb-oz, servings
│   │   │   ├── ripple_rules.yaml   ← editable ripple-effect rule pack
│   │   │   └── rules.py            ← rule pack loader
│   │   ├── llm/              ← (M3) provider gateway, prompts, cache
│   │   ├── routes/           ← (M8) API endpoints
│   │   └── export/           ← (M10) PDF / XLSX / CSV / PNG
│   └── tests/                ← pytest suite
└── frontend/                 ← (M9) Next.js app
```

Generated at runtime and git-ignored: `.venv/`, `data/cache/` (extraction cache and page renders), `data/sessions/`, `data/briefforge.db`.

---

## Roadmap and progress

**This section is the live tracker. Update it in the same commit as the work.**
Status: ✅ done · 🟡 in progress · ⬜ not started · ✂️ cut / stretch

### Round 1 — 2-day build

#### Day 1: backend (goal: a curl script reaches *finalize*)

| # | Milestone | Acceptance test | Status |
|---|---|---|---|
| M0 | Scaffold: repo, env, `/health`, Makefile, sample files | `/health` returns `ok` | ✅ |
| M1 | Extractor: elements, panels, barcode, page PNGs | Elements include `480g` and the full tagline; bboxes on page | ✅ (6 tests) |
| M2 | `units.py` + ripple rule pack loader | 600 g → 21.16 oz / 1 lb 5.2 oz; servings maths; rules load | ✅ (14 tests) |
| M3 | LLM gateway (Groq, cache, JSON repair) + email parser | Sample email → exactly C1–C5; every quote is a substring | ⬜ needs `GROQ_API_KEY` |
| M4 | Locator: exact → fuzzy → adjudication, all occurrences | Each change → element IDs, or a visible `not_found` | ⬜ |
| M5 | Ripple engine + LLM proposals + verifier | oz, servings, ingredient order, sugars question, no-added-sugar claim all appear | ⬜ |
| M6 | Reconcile (email / artwork / sheet), questions, LangGraph interrupts | Email edited to "from 454 g" triggers a conflict; graph resumes after the answer | ⬜ |
| M7 | Assemble six-column rows + Do-Not-Change list | Every row has a source and a verified current value | ⬜ |
| M8 | FastAPI routes + SSE streaming | curl script runs the sample to finalize | ⬜ |

#### Day 2: product surface (goal: recorded demo)

| # | Milestone | Acceptance test | Status |
|---|---|---|---|
| M9 | Next.js 4-step UI (Upload → Check → Review → Export), artwork viewer with highlights | Full sample run with no console errors | ⬜ |
| M10 | Exports: PDF, XLSX, CSV, annotated PNG | PDF opens with six columns, Do-Not-Change list, numbered callouts | ⬜ |
| M11 | Offline demo mode (commit LLM cache), keyboard shortcuts, polish | Network off + `DEMO_OFFLINE=1` → sample run succeeds | ⬜ |
| M12 | README final pass, architecture diagram, ASSUMPTIONS.md, 110 s demo video | Submission checklist complete | ⬜ |

**If we fall behind, cut in this order:** annotated PNG → XLSX export → dark mode → LLM ripple suggestions (the rules still run).

### Stretch / later rounds

| Item | Why it was deferred | Status |
|---|---|---|
| Semantic search rung (FastEmbed) | Exact + fuzzy + LLM adjudication covers the sample | ✂️ |
| OCR fallback for outlined text | Sample has a live text layer; a warning banner is shown instead | ✂️ |
| Vision model for logos, icons and barcode digits | Barcode is found from vector geometry | ✂️ |
| Cloud deploy (Render + Vercel), Postgres | Demo is run locally | ✂️ |
| Playwright end-to-end UI test | Time | ✂️ |
| "Ask about this row" panel | Optional in the spec | ✂️ |
| Learning from user edits → suggested new rules | Needs usage data | ✂️ |
| Problem 2 reuse (artwork vs rulebook checker) | Shares extractor, verifier and viewer | ✂️ |

### Changelog

| Date | Round | Change |
|---|---|---|
| 2026-12-02 | 1 | M0–M2 complete: extractor, units, rule pack, 20 tests passing |

---

## Contributing workflow

1. Branch from `main`: `git checkout -b <your-name>/<milestone>`, e.g. `tanmay/m3-email-parser`.
2. Run `make test` before every commit; all tests must pass.
3. **Update the roadmap table and changelog above** in the same commit as the work.
4. Add any new assumption to `ASSUMPTIONS.md`.
5. Never commit `.env`, API keys or `data/cache/`.
6. Push your branch, open a PR into `main`, and merge after review.

Design rules every change must keep:

- **Artwork-agnostic.** Never hard-code coordinates or strings from the sample artwork.
- **Closed-world IDs.** The LLM only chooses among element IDs the extractor produced; anything else is discarded and logged.
- **Code does the maths.** All conversions and servings calculations live in `knowledge/units.py`.
- **No silent failures.** Not-found, ambiguous or unreadable items become visible conflicts or flags.

---

## Further documents

- [`ROADMAP.md`](ROADMAP.md): scope decisions and what we found in the real sample files
- [`ASSUMPTIONS.md`](ASSUMPTIONS.md): assumptions taken where the brief is ambiguous
