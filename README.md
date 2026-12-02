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
| Read the email and extract every requested change | LLM parser produces atomic changes (C1…Cn); every quote is checked to be an exact substring of the email | Done (M3) |
| Locate each affected element on the artwork | Deterministic PDF extraction plus exact/fuzzy search, all occurrences, with bounding boxes | Extraction done; locator planned (M4) |
| Find changes the email did not mention | Ripple Engine: an editable YAML rule pack, plus LLM suggestions checked against the artwork | Done (M5) |
| Detect conflicts and ask the user to resolve them | Compares email, artwork and content sheet; each conflict carries evidence and a default | Planned (M6) |
| Ask follow-up questions for missing information | At most 6 questions, each with a reason and a default; skipping never blocks | Planned (M6) |
| Brief as a table: Element, Current value, New value, Location, Reason, Source | Assembler plus verifier produce exactly these six columns | Planned (M7) |
| List elements the designer must not change | Do-Not-Change list, grouped, with protected neighbours | Planned (M7) |
| Accept, edit or reject each row before finalising | Review table with per-row controls and an audit log; Finalize is blocked while rows are pending | Backend done (M6a); UI next (M9) |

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
         (code)      (LLM)   (code+LLM)  (rules+LLM)   (code)
 XLSX ─┘                                         │
                                                 ▼
                                   assemble ─► verify ─► review ◄─┐ (accept / edit / reject)
                                    (code+LLM)   (code)      │      │
                                                            └──────┘ ─► finalize ─► export
```

| Stage | What it does | AI or code |
|---|---|---|
| **extract** | PyMuPDF reads every text block with its exact string, bounding box and font size. Fold lines and dieline labels identify panels (front, back, side, flaps). Printer marks are separated from artwork copy. Curved headlines are rebuilt. The barcode is detected from vector bars. | Code |
| **parse_email** | Splits the email into numbered sentences S1…Sn and extracts atomic changes as JSON | LLM (Gemini Flash), post-checked by code |
| **locate** | Exact, then fuzzy, then LLM adjudication. Returns *every* occurrence; nothing found becomes a visible conflict | Code; fast LLM only for ties |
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
| LLM | Google Gemini: `gemini-3.5-flash` (reasoning), `gemini-3.5-flash-lite` (light tasks), automatic fallback to other Flash models when one is overloaded. Groq (Llama) supported as a backup provider. All set in `.env` |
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
- A **Gemini API key** (free, no card): <https://aistudio.google.com> → *Get API key* → *Create API key*. Each team member uses their own.

### Setup

```bash
git clone <repo-url> && cd "Esko AIForge"

# 1. Python environment + dependencies
make setup

# 2. Configuration
cp .env.example .env
#    then edit .env and set GEMINI_API_KEY=...

# 3. Check the key and models work (never prints the key)
cd backend && ../.venv/bin/python -m app.llm.check && cd ..

# 4. Frontend dependencies (once the frontend exists, M9+)
cd frontend && npm install && cd ..
```

### Configuration (`.env`)

| Variable | Purpose | Default |
|---|---|---|
| `LLM_PROVIDER` | `gemini` or `groq` | `gemini` |
| `GEMINI_API_KEY` | Gemini key (required for live runs) | — |
| `GROQ_API_KEY` | Only if `LLM_PROVIDER=groq` | — |
| `REASONING_MODEL` | Model for email parsing and ripple suggestions | `gemini-3.5-flash` |
| `FAST_MODEL` | Model for adjudication and wording | `gemini-3.5-flash-lite` |
| `MODEL_FALLBACKS` | Comma list tried when a model is overloaded (503) or retired (404) | `gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-3.1-flash-lite` |
| `LLM_TIMEOUT_S` | Seconds to wait for one model before moving to the next | `25` |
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
make typecheck  # pyright (same checker as VS Code Pylance); must report 0 errors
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
├── Makefile                  ← setup / backend / frontend / dev / test / typecheck
├── pyrightconfig.json        ← type-checker settings shared by VS Code and `make typecheck`
├── .env.example              ← configuration template (copy to .env)
├── data/
│   └── samples/              ← artwork.pdf, content_sheet.xlsx, email.txt
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py           ← FastAPI app, CORS, /health
│   │   ├── config.py         ← env vars, thresholds, data paths
│   │   ├── models.py         ← Pydantic models (elements, changes, conflicts, rows …)
│   │   ├── graph.py          ← LangGraph agent: runs the stages, pauses for the user, session interface for routes
│   │   ├── db.py             ← sessions + audit log + agent checkpoints (SQLite)
│   │   ├── pipeline/
│   │   │   ├── extract.py    ← PDF → elements, panels, barcode, page renders
│   │   │   ├── email_parser.py ← (M3) email → sentences + atomic changes
│   │   │   ├── locator.py    ← (M4) where each change sits on the artwork
│   │   │   ├── ripple.py     ← (M5) implied changes from the rule pack + LLM
│   │   │   ├── verify.py     ← (M5) deterministic row checks
│   │   │   ├── sheet.py      ← (M6) content-sheet reader
│   │   │   ├── conflicts.py  ← (M6) conflicts + follow-up questions
│   │   │   └── assemble.py   ← (M7) six-column rows + Do-Not-Change list
│   │   ├── knowledge/
│   │   │   ├── units.py            ← all arithmetic: g↔oz, lb-oz, servings
│   │   │   ├── ripple_rules.yaml   ← editable ripple-effect rule pack
│   │   │   └── rules.py            ← rule pack loader
│   │   ├── llm/
│   │   │   ├── gateway.py    ← the only way to call an LLM: Gemini/Groq, retries, fallback, cache
│   │   │   ├── prompts.py    ← system prompts
│   │   │   └── check.py      ← `python -m app.llm.check` live key test
│   │   ├── routes/           ← (M8) API endpoints
│   │   └── export/           ← (M10) PDF / XLSX / CSV / PNG
│   └── tests/                ← pytest suite; fixtures/sample_state.json = golden result for the sample
└── frontend/                 ← (M9) Next.js app
```

Every source file starts with a header: **what it is for / where it sits in the workflow / what it shows on the frontend**. Files marked (M*) are stubs with agreed signatures, implemented in that milestone.

Generated at runtime and git-ignored: `.venv/`, `data/cache/` (extraction cache and page renders), `data/sessions/`, `data/briefforge.db`, `data/checkpoints.db`. `data/llm_cache/` is committed so the demo can run offline.

---

## Roadmap and progress

**This section is the live tracker. Update it in the same commit as the work.**
Status: ✅ done · 🟡 in progress · ⬜ not started · ✂️ cut / stretch

### Round 1 — 2-day build

#### Day 1: backend (goal: a curl script reaches *finalize*)

| # | Milestone | Acceptance test | Status |
|---|---|---|---|
| M0 | Scaffold: repo, env, `/health`, Makefile, sample files | `/health` returns `ok` | ✅ |
| M1 | Extractor: elements, panels, barcode, page PNGs | Elements include `480g` and the full tagline; bboxes on page | ✅ |
| M2 | `units.py` + ripple rule pack loader | 600 g → 21.16 oz / 1 lb 5.2 oz; servings maths; rules load | ✅ |
| M2.5 | Shared contract: models, stubs, golden fixture, `docs/CONTRACTS.md` | Fixture matches models and the real artwork | ✅ |
| M3a | LLM gateway: Gemini (+ Groq backup), retries, model fallback, JSON repair, offline cache, live check | Fake-model tests pass; live check answers on both models | ✅ |
| M3b | Email parser: quote-aware sentence split, one LLM call, code post-checks (verbatim quotes, no invented numbers, merge/dedupe) | Sample email → exactly C1–C5; every quote is a substring | ✅ |
| M4 | Locator: exact → fuzzy → adjudication, all occurrences | Each change → element IDs, or a visible `not_found` | ⬜ |
| M5a | Ripple engine: 15 rule handlers + AI proposals (closed-world ids, verbatim evidence, confidence ≤ 0.7) | oz, servings, ingredient order, every sugar value, no-added-sugar claim all appear | ✅ |
| M5b | Verifier | A made-up current value is flagged; an unknown element ID is dropped | ⬜ |
| M6a | LangGraph agent (two pauses, SQLite checkpoints, session interface) + database and audit log | Pauses for questions, resumes after answers and after a restart; finalize blocked while rows pending; every decision audit-logged | ✅ |
| M6b | Content sheet, reconcile, questions | Email edited to "from 454 g" triggers a conflict | ⬜ |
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
| 2026-12-02 | 1 | M2.5: shared contract (models, owner stubs, golden fixture, CONTRACTS.md) |
| 2026-12-02 | 1 | M3a: LLM gateway on Gemini with model fallback and offline cache (switched from Groq: console login failed; Gemini free tier, no card) |
| 2026-12-02 | 1 | Every file documented with the standard header; full type hints, pyright 0 errors, `make typecheck`; Makefile `.PHONY` fix; 39 tests passing |
| 2026-12-02 | 1 | M3b: email parser — sample gives exactly C1–C5 live and offline (cached reply in `data/llm_cache/`). Gateway: 25 s timeout per model, busy models skipped for 5 min; blank numeric `.env` values fall back to defaults. 59 tests passing |
| 2026-12-02 | 1 | M5a: ripple engine — on the sample: add US oz statement, servings 8 → about 7, date syrup position, all 3 sugar values, NO ADDED SUGAR badge (split across 2 elements), carton, allergen and vegan checks; AI proposals filtered by closed-world rules. Fixture: 10 implied / 15 rows, question ids = rule keys. 73 tests passing |
| 2026-12-02 | 1 | M6a: LangGraph agent + db — full sample run: pause for 3 conflicts / 5 questions (defaults applied), resume after a simulated restart, 15 rows, finalize refused while pending, accept/edit/reject/manual rows, final v1, 19 audit entries. Unmerged stages use the fixture for the sample only. 81 tests passing |

---

## Contributing workflow

1. Work on your own branch from `master`: `git checkout -b <your-name> origin/master`; rebase on `origin/master` daily.
2. Run `make test` and `make typecheck` before every push; both must be clean.
3. **Update the roadmap table and changelog above** in the same commit as the work.
4. Add any new assumption to `ASSUMPTIONS.md`.
5. Never commit `.env`, API keys or `data/cache/`.
6. Push your branch, open a PR into `master`, and merge after review.

Design rules every change must keep:

- **Artwork-agnostic.** Never hard-code coordinates or strings from the sample artwork.
- **Closed-world IDs.** The LLM only chooses among element IDs the extractor produced; anything else is discarded and logged.
- **Code does the maths.** All conversions and servings calculations live in `knowledge/units.py`.
- **No silent failures.** Not-found, ambiguous or unreadable items become visible conflicts or flags.

---

## Further documents

- [`ROADMAP.md`](ROADMAP.md): scope decisions and what we found in the real sample files
- [`ASSUMPTIONS.md`](ASSUMPTIONS.md): assumptions taken where the brief is ambiguous
