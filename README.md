# BriefForge

**Turn a packaging change-request email into a designer-ready revision brief — including the changes the email forgot.**

A brand manager writes *"we're moving Berry Crunch from 480 g to 600 g and replacing the honey with date syrup"*.
The design agency needs to know **every** element on the carton that changes, exactly where it is, what it becomes, and what must be left alone.
BriefForge reads the email and the artwork PDF (plus an optional content sheet), finds every affected element, works out the knock-on changes, asks only the questions it cannot answer itself, and produces a six-column brief that a human approves row by row.

> Built for the Esko AIForge Hackathon — Problem 1: *Artwork Change Request to Revision Brief*.

---

## Contents

- [What it produces](#what-it-produces)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Inputs](#inputs)
- [Using the web app](#using-the-web-app)
- [Configuration](#configuration)
- [Usage](#usage)
- [HTTP API](#http-api)
- [Database](#database)
- [Evaluation](#evaluation)
- [Project structure](#project-structure)
- [Development guide](#development-guide)
- [Troubleshooting](#troubleshooting)
- [Known limitations](#known-limitations)
- [Implementation status](#implementation-status)
- [Further documentation](#further-documentation)

---

## What it produces

Input: the Dancing Fish *Berry Crunch* 480 g carton (`data/samples/artwork.pdf`) and this email:

> Hi team, we are moving Berry Crunch from 480 g to 600 g from the next production run. We are also simplifying the recipe: the oil is now sunflower oil only, and we are replacing the honey with date syrup. Please remove the line "Start tapping, swishing & shaking your tail fins!" as marketing is replacing it with new copy "Berry good mornings start with a splash of crunch". The new barcode is coming from the GS1 team next week, so leave that empty for now.

Output (abridged) — the email asks for 5 changes; BriefForge finds 15 rows:

| Element | Current value on artwork | New value | Location | Source |
|---|---|---|---|---|
| Net weight | `480g` | `600g` | Back panel | Email S1 |
| US net weight — add | *(none on pack)* | `NET WT 21.16 OZ (1 LB 5.2 OZ) 600g` | Back panel | Rule R-WEIGHT-02 |
| Servings per container | `8 servings per container` | `about 7 servings per container` | Left panel | Rule R-WEIGHT-03 |
| Ingredients — honey | `Honey (1%)` | `Date Syrup (1%)` | Back panel | Email S3 |
| Nutrition sugars (×3 places) | `Total Sugars 18g …`, `Sugars 2.4g`, `… sugars 15 g` | TBD — from lab | Left + back panels | Rule R-ING-04 |
| `NO ADDED SUGAR` badge | `NO ADDED SUGAR` | Review with regulatory | Top flap | Rule R-ING-06 |
| Barcode | current barcode | LEAVE EMPTY — keep quiet zone | Back panel | Email S5 |
| … | | | | |

Plus a grouped **Do-Not-Change** list (brand identity, product identity, other nutrition values, claims, dieline marks, barcode quiet zone), **conflicts** with evidence (e.g. content sheet says *Honey 9%*, artwork says *1%*), and **follow-up questions** with defaults.
Every row carries its evidence, a confidence score and an accept / edit / reject status; every decision is audit-logged.

---

## How it works

```
                    ┌──────────── PAUSE: questions & conflicts ◄── user answers (or accepts defaults)
                    │                                │
 PDF  ─► extract ─► parse_email ─► locate ─► ripple ─► reconcile ─► assemble ─► verify ─► review ─► finalize ─► export
 Email ─┘  (code)    (LLM+code)    (code)   (rules+LLM)   (code)       (code)     (code)     │
 XLSX ─┘                                                                                    └─ PAUSE: accept / edit / reject
```

| Stage | Responsibility | AI or code |
|---|---|---|
| **extract** | Reads every text block from the PDF with its exact string, bounding box and font size. Detects panels from fold lines and dieline labels (or from content when labels are missing), separates printer marks from artwork copy, rebuilds curved and letter-spaced text, merges rotated badge lines, never lets an element span two panels, detects the barcode from vector bars. | Code (PyMuPDF) |
| **vision** | Gemini looks at the rendered page: logos, certification marks, badges, icons and illustrations become extra elements with their own ids and boxes; barcode digits are read; pages with no live text are OCR'd. | LLM (vision), results become extracted elements |
| **parse_email** | Splits the email into numbered sentences and extracts atomic changes. Code then enforces that every quote is the email's own words, numbers are not invented, and duplicates are merged. | LLM + code checks |
| **locate** | Finds every occurrence of each change on the artwork (exact → fuzzy → LLM tie-break over known IDs only). | Code (+ LLM for ties) |
| **ripple** | Applies an editable rule pack (`ripple_rules.yaml`) to find knock-on changes — ounces, servings, ingredient order, sugar values, claims, allergens — then asks the LLM for anything else, keeping only suggestions that cite a real element verbatim. | Rules + LLM |
| **reconcile** | Compares email, artwork and content sheet; raises conflicts with evidence and asks at most 6 questions, each with a default. | Code |
| **assemble / verify** | Builds the six-column rows and the Do-Not-Change list; re-checks every row against the artwork and recomputes every number. | Code |
| **review** | The agent pauses while a human accepts, edits or rejects each row; finalising is blocked while any row is pending. | Human |

The stages are orchestrated by a **LangGraph** state machine that checkpoints its state to the database after every step, so a session paused for questions or review survives a server restart.

### Design principles

- **The LLM proposes, code disposes.** Current values and locations come only from the PDF. The model may only choose among element IDs the extractor produced; anything else is discarded.
- **Code does the maths.** All unit conversions and servings calculations live in `knowledge/units.py`; the LLM is never asked to compute.
- **No silent failures.** Anything not found, ambiguous or unreadable becomes a visible conflict, flag or low-confidence row.
- **Artwork-agnostic.** Nothing is hard-coded to the sample; panels, barcode and copy are detected from generic structure.

### Tech stack

| Layer | Choice |
|---|---|
| Language / runtime | Python 3.12 |
| API | FastAPI, Server-Sent Events |
| Agent orchestration | LangGraph (interrupts + SQLite checkpointer) |
| PDF | PyMuPDF |
| Matching | RapidFuzz |
| LLM | Google Gemini (default) or Groq, behind a single gateway with retries, model fallback and a disk cache |
| Data models | Pydantic v2 |
| Persistence | SQLite via SQLAlchemy, schema managed by Alembic migrations (no database server needed) |
| Frontend | Next.js + React + Tailwind (`frontend/`) |
| Exports | ReportLab (PDF), openpyxl (XLSX), csv |
| Quality | pytest, pyright |

---

## Quick start

### 1. Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | **3.12** (PyMuPDF has no wheels for 3.14+ yet) | managed for you by `uv` |
| [uv](https://docs.astral.sh/uv/) | latest | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| make | any | preinstalled on macOS / Linux |
| Node.js | 20+ | only for the frontend |

### 2. Install

```bash
git clone https://github.com/Tanthetaa45/BRIEFFORGE.git
cd BRIEFFORGE
make setup                 # creates .venv (Python 3.12) and installs backend/requirements.txt
```

### 3. See it work — no API key needed

```bash
make demo-offline
```

Runs the full pipeline on the bundled sample using the LLM replies committed in `data/llm_cache/`, prints live progress, the 15-row brief and the Do-Not-Change list, then accepts every row and finalises. Takes well under a second.

No `.env` or API key is needed for this step. Data is stored in SQLite files under `data/` (created automatically).

### 4. Run it live with your own key

1. Get a free Gemini API key: <https://aistudio.google.com> → **Get API key** → **Create API key**.
2. Create your local config and add the key:
   ```bash
   cp .env.example .env
   # edit .env:  GEMINI_API_KEY=your-key
   ```
3. Check the key and models (never prints the key):
   ```bash
   cd backend && ../.venv/bin/python -m app.llm.check && cd ..
   ```
4. Run the demo against the live model:
   ```bash
   make demo
   ```

`.env` is git-ignored — never commit it.

### 5. Open the web app

```bash
make dev                   # backend on http://localhost:8000 + frontend on http://localhost:3000
```

The first time, install the frontend dependencies with `cd frontend && npm install`. Open <http://localhost:3000>
and either click **Launch Sample Session** or upload your own files (see [Inputs](#inputs)).

---

## Inputs

| Input | Required | What it is | What BriefForge does with it |
|---|---|---|---|
| **Artwork PDF** | yes | The current approved artwork: a flat dieline / carton, a multi-page label booklet, a scanned label, or a product photo saved as PDF | Every text block, logo, mark, barcode and panel becomes an element with an id and a box. Pages without live text are read with OCR. This is the **only** source of current values and locations. |
| **Change email** | yes | The request as the product or brand team wrote it: plain text, any tone, any length. Quotes, informal shorthand, units (g, oz, lb), percentages with a decimal point or comma, and non-English packs are all fine | Split into numbered sentences, then into atomic changes (theme: weight / recipe / copy / barcode / other; action: replace / remove / add / leave empty). Every row's *Source* column points back to the sentence. |
| **Content sheet XLSX** | no | The brand's master copy (net weight, ingredients, allergens, servings, UPC, marketing copy, claims, nutrition) | A third source of truth. When it disagrees with the artwork or the email you get a conflict card that cites the cell, e.g. *"Honey (9%) — Content Sheet - US!B26"*. |

Without a content sheet everything still works; you only lose the sheet-versus-artwork checks.

**A good email names the old and the new value** (*"480 g becomes 600 g"*, *"replace the honey with date syrup"*,
*"remove the line 'Start tapping…'"*). Where it is vague, BriefForge asks — at most six questions, each with a
default you can accept.

---

## Using the web app

| Step | Screen | What you do |
|---|---|---|
| 1. Upload | Home page | Drop the artwork PDF, paste the email, optionally drop the content sheet — or click **Launch Sample Session**. |
| 2. Analyze & Check | Session page | Watch the stages stream in live (extract → parse email → locate → ripple → reconcile → assemble → verify). The artwork viewer shows every extracted element as a box; click one to inspect it. |
| 2b. Questions | Session page | If the agent needs you, a panel lists the conflicts and questions with defaults pre-selected. Submit, and the analysis resumes from where it paused. |
| 3. Review Brief | Session page | The six-column brief. Accept, edit or reject each row; add a row the agent missed; manage the Do-Not-Change list. Rejected rows move to a *Rejected changes* group. |
| 4. Export | Session page | **Finalize** (refused while any row is still pending), then download the brief as **PDF**, **XLSX**, **CSV**, or the **annotated artwork PNG**. |

Every answer and decision is written to the audit log, and the session survives a server restart.

---

## Configuration

All settings are read from `.env` at the repository root (see `.env.example`). Blank values fall back to the defaults.

| Variable | Purpose | Default |
|---|---|---|
| `LLM_PROVIDER` | `gemini` or `groq` | `gemini` |
| `GEMINI_API_KEY` | Gemini key (required for live runs with Gemini) | — |
| `GROQ_API_KEY` | Groq key (only if `LLM_PROVIDER=groq`) | — |
| `REASONING_MODEL` | Model for email parsing and ripple suggestions | `gemini-3.5-flash` |
| `FAST_MODEL` | Model for short adjudication tasks | `gemini-3.5-flash-lite` |
| `MODEL_FALLBACKS` | Comma-separated models tried when one is overloaded (429/503), slow or retired (404) | `gemini-3-flash-preview,gemini-3.5-flash-lite,gemini-3.1-flash-lite` |
| `LLM_TIMEOUT_S` | Seconds to wait for one model before falling back | `25` |
| `DEMO_OFFLINE` | `1` = replay cached LLM replies only; never touch the network | `0` |
| `CONF_HIGH`, `CONF_LOW` | Confidence thresholds for row colouring | `0.85`, `0.6` |
| `FUZZY_THRESHOLD` | Minimum fuzzy-match score for the locator | `88` |
| `ALLOWED_ORIGIN` | CORS origin of the frontend | `http://localhost:3000` |
| `NEXT_PUBLIC_API_URL` | Backend URL used by the frontend | `http://localhost:8000` |
| `DB_URL` | SQLAlchemy URL for sessions + audit log | blank → `sqlite:///data/briefforge.db` |

---

## Usage

### Make targets

| Command | What it does |
|---|---|
| `make setup` | Create `.venv` and install dependencies |
| `make demo` | Run the sample end to end in the terminal (live LLM, or cache) and print the brief |
| `make demo-offline` | Same, from cached LLM replies only — no network, no key |
| `make backend` | Start the FastAPI server on <http://localhost:8000> (health check: `/health`) |
| `make frontend` | Start the Next.js app on <http://localhost:3000> |
| `make dev` | Backend and frontend together |
| `make db-migrate` / `make db-revision m="…"` | Apply migrations / create a new one from model changes |
| `make db-reset` | Delete the local database files and recreate an empty schema |
| `make test` | Run the backend test suite |
| `make eval` / `make eval-offline` | Run the evaluation set (12 realistic emails) on the live model / from cached replies |
| `make eval-artworks` / `make eval-artworks-offline` | Run the generalisation suite (15 real artworks from the web, 16 cases) |
| `make eval-heldout` / `make eval-heldout-offline` | Run the held-out suite (14 artworks, 18 cases never tuned on) — the honest accuracy figure |
| `make typecheck` | Run pyright (same checker as VS Code Pylance); must report 0 errors |

### Run on your own artwork

```bash
cd backend
../.venv/bin/python -m app.demo --pdf /path/to/artwork.pdf --email /path/to/email.txt \
                                [--sheet /path/to/content_sheet.xlsx] [--finalize] [-v]
```

### Use it from Python

The agent's session interface (`backend/app/graph.py`) is what the API routes and the demo use:

```python
from app import graph

sid = graph.create_sample_session()            # or graph.create_session(pdf_path, email_text, sheet_path)

for event in graph.stream_events(sid):         # runs until the first pause
    print(event["stage"])                      # extract, parse_email, locate, ripple, conflicts, needs_input

graph.submit_answers(sid, {"Q-SERVING": "85 g, round to 'about 7'"})   # unanswered ones take defaults
for event in graph.stream_events(sid):         # resumes; ends with rows_ready
    pass

state = graph.get_state(sid)                   # rows, do_not_change, conflicts, questions, answers, ...
graph.decide_row(sid, "R12", "edited", "Remove the claim")
graph.decide_row(sid, "R1", "accepted")        # ... one decision per row
graph.finalize(sid)                            # refused (ValueError) while any row is pending
graph.audit_log(sid)                           # every decision with a timestamp
```

`run_until_interrupt(sid)` is the async equivalent of `stream_events`, used for SSE.

### Inspect what the extractor sees

```bash
cd backend
../.venv/bin/python -c "
from app.pipeline.extract import extract
for e in extract('../data/samples/artwork.pdf')['elements']:
    if e['kind'] != 'dieline':
        print(e['id'], e['panel'], e['kind'], repr(e['text'][:70]))
"
```

### Offline demo mode

Every LLM reply is cached in `data/llm_cache/`, keyed by a hash of the model, prompt and input. With `DEMO_OFFLINE=1` the gateway only replays the cache and never calls the network — ideal for live demos. To refresh the cache after changing a prompt, run the sample once online (`make demo`) and commit the new files in `data/llm_cache/`.

### Sample inputs

| File | Description |
|---|---|
| `data/samples/artwork.pdf` | Dancing Fish Berry Crunch granola carton, 480 g — flat dieline, one page |
| `data/samples/content_sheet.xlsx` | Content sheet: the optional third source of truth |
| `data/samples/email.txt` | The product-team email, verbatim |

---

## HTTP API

The FastAPI backend (`make backend`, interactive docs at <http://localhost:8000/docs>). All session routes are under `/sessions`.

| Method & path | Purpose |
|---|---|
| `GET /health` | Backend status (the frontend's "Backend connected" pill) |
| `POST /sessions` | Create a session from an uploaded artwork PDF, email text and optional content sheet |
| `POST /sessions/sample` | Create a session from the bundled sample |
| `GET /sessions/{id}/analyze` | **Server-Sent Events**: runs the agent and streams one frame per stage until it pauses (`needs_input`, `in_review`) or ends |
| `GET /sessions/{id}/state` | The full session state (changes, locators, conflicts, questions, rows, Do-Not-Change, status) |
| `GET /sessions/{id}/elements` | Extracted artwork elements and page sizes |
| `GET /sessions/{id}/pages/{n}.png` | Rendered artwork page (`?dpi=`) |
| `GET /sessions/{id}/issues` | Conflicts and questions waiting for an answer |
| `POST /sessions/{id}/answers` | Answer questions / conflicts; the next `/analyze` call resumes with them |
| `POST /sessions/{id}/brief` | The assembled brief rows and Do-Not-Change list |
| `PATCH /sessions/{id}/rows/{row_id}` | Accept, edit or reject one row |
| `POST /sessions/{id}/rows` | Add a manual row |
| `POST` · `PATCH` · `DELETE /sessions/{id}/do-not-change[/{group}]` | Manage Do-Not-Change groups |
| `POST /sessions/{id}/finalize` | Lock the brief as a numbered version (refused while rows are pending) |
| `GET /sessions/{id}/export?fmt=pdf\|xlsx\|csv\|png` | Download the finalised brief or the annotated artwork |

Exact request and response shapes: [`docs/CONTRACTS.md`](docs/CONTRACTS.md).

---

## Database

BriefForge uses **SQLite** — no database server to install or run. Two files are created automatically under `data/` (git-ignored):

| File | Contents |
|---|---|
| `data/briefforge.db` | **Sessions** (one per change request) and the **audit log** (every human decision) |
| `data/checkpoints.db` | **Agent checkpoints**: LangGraph's state after every step, so a session paused for questions or review survives a restart |

All access goes through SQLAlchemy, so pointing `DB_URL` at another database later needs no code changes in the rest of the app.

### Schema

| Table | Contents |
|---|---|
| `sessions` | `id`, artwork / content-sheet paths, `pdf_hash`, `email_text`, `is_sample`, `status` (`analyzing` · `needs_input` · `in_review` · `final`, enforced by a CHECK constraint), `final_version`, `pending_resume` (JSON: the user input the agent resumes with), `created_at` / `updated_at` (UTC) |
| `audit_log` | `id`, `session_id` (foreign key, deleted with its session), `at` (UTC), `actor`, `action` (`answer`, `accepted`, `edited`, `rejected`, `manual_row`, `finalize`), `target`, `before`, `after` |
| `alembic_version` | Current migration (`0001`) |

The schema is versioned with Alembic (`backend/migrations/`). The app applies pending migrations automatically on start-up; `make db-migrate` does the same from the command line. Foreign keys are switched on for every connection.

### Inspect the data

```bash
sqlite3 data/briefforge.db
```
```sql
-- latest sessions
SELECT id, status, final_version, created_at FROM sessions ORDER BY created_at DESC LIMIT 5;

-- what a reviewer decided, in order
SELECT at, action, target, before, after FROM audit_log WHERE session_id = '<id>' ORDER BY id;
```

### Reset

```bash
make db-reset      # deletes data/briefforge.db and data/checkpoints.db, recreates an empty schema
```

Tests always use their own temporary database, so they never touch your local data.

---

## Evaluation

`data/eval/cases.yaml` holds realistic change-request emails for the sample carton, each with the outcomes a correct brief must contain (and what it must **not** contain). `make eval` runs them through the real pipeline and reports pass / fail per check; `make eval-offline` replays cached model replies.

| Case | What it tests |
|---|---|
| paraphrase | the sample's five changes in completely different wording |
| informal | terse shorthand ("pls make it 500g n swap the honey…") |
| ounces | a weight given in oz, converted to grams |
| remove-claim | "drop the GMO free badge": the badge is removed, other mentions only flagged |
| new-allergen | almonds → cashews: the allergen statement must update |
| rename | "BERRY CRUNCH" renamed on every panel |
| add-flash | new copy placed on the named panel, plus a claim-substantiation check |
| barcode-digits | new UPC given instead of "leave empty" |
| percentage | 79% → 82% oats: one "confirm nutrition with the lab" row, no noise |
| no-change | a thank-you email: zero rows |
| lose-organic | a concept change: the USDA Organic mark and the "certified organic" claim |
| brand-rename | brand name in copy **and** in the logo artwork |

Current result: **12/12 cases, 60/60 checks**.

There are three suites. The first two are **regression** suites: their failures were fixed, so a perfect score
means *nothing broke*, not *the system is perfect*. The third is the honest accuracy figure.

| Suite | Cases | Purpose | Result |
|---|---|---|---|
| `data/eval/cases.yaml` | 12 emails on the sample carton | regression | 12/12 cases · 60/60 checks |
| `data/eval/artworks/cases.yaml` | 16 emails on 15 real artworks | regression (tuned against) | 16/16 cases · 43/43 checks |
| `data/eval/heldout/cases.yaml` | 18 emails on 14 new artworks | **held-out** (never tuned on) | **10/18 briefs fully correct (56%)** |

### Generalisation suite: 15 real artworks

To make sure BriefForge is not tuned to one carton, `data/eval/artworks/` holds **15 real packs found online**
(sources and licences in `data/eval/artworks/SOURCES.md`) with one realistic change email each:

| Group | Artworks | What they stress |
|---|---|---|
| Dietary supplements (NIH label database) | 5 flat labels | no dieline, vertical / per-letter tracked headings, g + lb + oz statements, tablet counts |
| Pesticide labels (US EPA) | 4 multi-page booklets, 2 of them scans | multi-page, OCR-garbled text layers, compositions totalling 100%, bilingual signal words |
| Product photos (Open Food Facts) | 6 photos, no text layer | OCR, a 90°-rotated can, French copy, a tiny bilingual EN/ES list, lb-oz-g weights |

Current result: **16/16 cases, 43/43 checks** (`make eval-artworks`). Its first run scored 11/15 and exposed the
fixes now in the pipeline: weight statements rewritten in every unit, serving sizes read in grams, the
"other ingredients" share recomputed, two edits to one element merged, translated ingredient lists updated.
The 16th case is a real session (English email, French chocolate pack) that exposed decimal-comma figures
(`4.5%` in the email, `4,5%` on the pack), French nutrition-panel names and French claim words.

### Held-out suite: 14 artworks never tuned on

`data/eval/heldout/` holds 14 artworks the pipeline had never seen — OTC drug cartons and labels (DailyMed),
supplements (NIH DSLD), food packs in English, German, French, Italian and multi-language (Open Food Facts) and a
cosmetic (Open Beauty Facts) — with 18 emails. The expected results were written from the artwork alone and
frozen in `MANIFEST.sha256` **before** the first run; nothing was fixed afterwards. Sources and licences:
`data/eval/heldout/SOURCES.md`. Full breakdown: `data/eval/heldout/RESULTS.md`.

| Measure (first contact) | Score |
|---|---|
| Automated checks | 13/18 cases · 24/29 checks (72%) |
| **Briefs fully correct, every row read by hand** | **10/18 (56%)** |
| Requested changes with a fully correct row | 14/21 (67%) |
| Requested changes placed on the right element | 19/21 (90%) |

What works: OTC cartons including an upside-down panel and a dosing table, sizes in `FL OZ (mL)`, storage
temperatures, French and Italian ingredient edits, decimal commas, picking `4.5%` without touching `44.5%`.
What fails is listed under [Known limitations](#known-limitations).

**Rule:** when a held-out case is fixed it is no longer held-out — move it to `data/eval/artworks/cases.yaml`
and build a fresh held-out set (ideally written by someone who did not work on the fix).

Add a case whenever a real email or artwork produces a wrong brief; fix it; keep it.

---

## Project structure

```
.
├── Makefile                      setup · demo · db-* · backend · frontend · dev · test · typecheck
├── pyrightconfig.json            type-checker settings shared by VS Code and `make typecheck`
├── .env.example                  configuration template (copy to .env)
├── ROADMAP.md                    scope decisions and findings from the sample files
├── ASSUMPTIONS.md                every assumption made where the brief was ambiguous
├── docs/
│   └── CONTRACTS.md              interfaces between modules: stage signatures, session API, HTTP API, SSE events
├── data/
│   ├── samples/                  hackathon inputs (artwork.pdf, content_sheet.xlsx, email.txt)
│   ├── eval/cases.yaml           evaluation set: emails + expected brief contents
│   ├── eval/artworks/            15 real test artworks + cases.yaml + SOURCES.md (regression)
│   ├── eval/heldout/             14 held-out artworks + frozen cases.yaml, MANIFEST.sha256, RESULTS.md, SOURCES.md
│   └── llm_cache/                cached LLM replies for offline demos (committed)
├── backend/
│   ├── requirements.txt
│   ├── alembic.ini               migration CLI settings (URL comes from .env)
│   ├── migrations/               Alembic environment + versions/ (schema history)
│   ├── app/
│   │   ├── main.py               FastAPI app, CORS, router registration, /health
│   │   ├── config.py             settings from .env, data paths, thresholds
│   │   ├── models.py             Pydantic models: elements, changes, locators, conflicts, questions, rows
│   │   ├── graph.py              LangGraph agent + session interface used by routes and the demo
│   │   ├── db.py                 sessions, audit log, agent checkpoints (SQLite)
│   │   ├── demo.py               terminal demo (`make demo`)
│   │   ├── evaluate.py           evaluation harness (`make eval`)
│   │   ├── pipeline/
│   │   │   ├── extract.py        PDF → elements, panels, barcode, page renders
│   │   │   ├── vision.py         logos / marks / icons, barcode digits, OCR (Gemini vision)
│   │   │   ├── email_parser.py   email → numbered sentences + atomic changes
│   │   │   ├── locator.py        where each change sits on the artwork
│   │   │   ├── ripple.py         implied changes: rule pack + LLM suggestions
│   │   │   ├── sheet.py          content-sheet reader
│   │   │   ├── conflicts.py      conflicts + follow-up questions
│   │   │   ├── assemble.py       six-column rows + Do-Not-Change list
│   │   │   └── verify.py         deterministic row checks
│   │   ├── knowledge/
│   │   │   ├── ripple_rules.yaml editable ripple-effect rule pack
│   │   │   ├── rules.py          rule-pack loader
│   │   │   └── units.py          all arithmetic: g ↔ oz, lb-oz, servings
│   │   ├── llm/
│   │   │   ├── gateway.py        the only way to call an LLM: providers, retries, fallback, cache
│   │   │   ├── prompts.py        system prompts
│   │   │   └── check.py          live key / model check
│   │   ├── routes/               HTTP endpoints (sessions, review, export)
│   │   └── export/               PDF / XLSX / CSV brief, annotated PNG
│   └── tests/
│       ├── conftest.py           shared fixtures: isolated SQLite database per test
│       ├── fixtures/             golden pipeline result for the sample + its builder
│       ├── test_*.py             extractor, units, contract tests
│       └── <name>/               per-contributor test folders
└── frontend/                     Next.js 16 + React 19 + Tailwind 4
    └── src/
        ├── app/                  routes: `/` (upload) and `/sessions/[sessionId]` (analysis, questions, review, export)
        ├── components/
        │   ├── upload/           upload form + file drop zones
        │   ├── analysis/         live stage timeline, summary, questions / conflicts panel
        │   ├── artwork/          artwork viewer with element boxes + element inspector
        │   ├── review/           brief table, manual rows, Do-Not-Change manager, exports
        │   ├── layout/           app shell, workflow stepper, theme toggle
        │   └── ui/               Alert, Badge, Button, Card
        └── lib/                  typed API client, SSE client, session hook, types mirroring backend models
```

Generated at runtime and git-ignored: `.venv/`, `data/cache/` (extraction cache, page renders), `data/sessions/`, `data/briefforge.db`, `data/checkpoints.db`.

Every source file starts with a header describing **what it is for**, **where it sits in the workflow** and **what it shows on the frontend** — start there when reading the code.

---

## Development guide

### Workflow

```bash
git checkout -b <your-branch> origin/master
# ... work ...
make test && make typecheck        # both must be clean before pushing
git push -u origin <your-branch>   # then open a pull request into master
```

After pulling `master`, run `make setup` if `backend/requirements.txt` changed and `make db-migrate` if `backend/migrations/` changed.
Rebase on `origin/master` regularly. Shared contracts (`models.py`, `docs/CONTRACTS.md`, the fixture) change in small, separate pull requests.

### Tests

| Location | Covers |
|---|---|
| `tests/test_extract.py` | Extraction on the real sample: weight, tagline, panels, dieline marks, barcode, geometry |
| `tests/test_units.py` | Every computed number and the rule-pack loader |
| `tests/test_contract.py` | The golden fixture matches the models and the real artwork |
| `tests/tanmay/test_db.py` | Migrations match the models, typed columns, JSON round-trip, constraints, cascade, audit order |
| `tests/<name>/` | Per-module tests (gateway, email parser, ripple engine, agent, …) |
| `tests/conftest.py` | Shared `isolated_db` fixture: a clean, migrated SQLite database per test (never touches `data/briefforge.db`) |

Tests never call the network: LLM calls use an injected fake model (`gateway.set_client`). One live test is opt-in:

```bash
cd backend && BRIEFFORGE_LIVE=1 ../.venv/bin/python -m pytest tests -k live
```

### Add a ripple rule

1. Add an entry to `backend/app/knowledge/ripple_rules.yaml` (id, trigger, generic `targets` regexes, `handler`, `confidence`, `reason`, optional `question`).
2. If no existing handler fits, add a function to `backend/app/pipeline/ripple.py` decorated with `@handler("<name>")` that returns `ImpliedChange` rows via `ctx.row(...)`. Take every number from `knowledge/units.py`.
3. Add a test in your test folder using a small synthetic carton (see `tests/tanmay/test_ripple.py`).

### Change a prompt or the golden fixture

- **Prompts** live in `backend/app/llm/prompts.py`. Changing one changes its cache key — re-run `make demo` online and commit the new `data/llm_cache/` files.
- **The fixture** is built by `backend/tests/fixtures/build_sample_state.py`. After changing `models.py` or the extractor, regenerate and re-run the contract test:
  ```bash
  cd backend && ../.venv/bin/python -m tests.fixtures.build_sample_state && ../.venv/bin/python -m pytest tests/test_contract.py
  ```

### Change the database schema

The schema is owned by Alembic migrations in `backend/migrations/versions/`.

1. Edit the models in `backend/app/db.py`.
2. Generate a migration from the difference and review it:
   ```bash
   make db-revision m="add reviewer name to audit log"
   ```
3. Apply it with `make db-migrate` (the app also upgrades automatically on start-up), and run `make test`.

LangGraph's checkpoint tables live in a separate file (`data/checkpoints.db`) and are managed by LangGraph itself.

### Add an LLM provider

Write a function `(model, messages, temperature) -> str` in `backend/app/llm/gateway.py`, register it in `PROVIDERS`, add its key to `config.py` and `.env.example`. Retries, fallback, validation and caching apply automatically.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `make setup` fails building PyMuPDF | Wrong Python. The Makefile uses `uv venv --python 3.12`; make sure `uv` is installed. |
| `make backend` prints "up to date" | Old Makefile without `.PHONY` — pull the latest `master`. |
| Frontend type-check: `Cannot find name 'LayoutProps'` | Generated route types are missing on a fresh clone: `cd frontend && npx next typegen`. |
| The UI shows *Backend offline* | Start `make backend`, and check `ALLOWED_ORIGIN` in `.env` equals the frontend URL. |
| A session stops at *needs input* | By design: answer the questions (or accept the defaults) and the next analysis call resumes. |
| `app.llm.check` shows `HTTP 404 … no longer available` | The model was retired for your key. Set `REASONING_MODEL` / `FAST_MODEL` in `.env` to a model your key lists. |
| Live runs are slow, logs show `failed after 25s` | Gemini models are overloaded. The gateway falls back automatically and skips a failed model for 5 minutes. For demos use `make demo-offline`, or pin `REASONING_MODEL=gemini-3.5-flash-lite`. |
| `offline mode: no cached response` | `DEMO_OFFLINE=1` with an input that was never run online. Run it once with `DEMO_OFFLINE=0`. |
| `table sessions already exists` / `no such column` on start-up | Database files created before migrations existed. Run `make db-reset` (local data only). |
| Red underlines in VS Code | Select the interpreter `./.venv/bin/python` (*Python: Select Interpreter*) and reload the window. `make typecheck` should report 0 errors. |
| Demo prints "demo data used for unmerged stages: parse_email" | The LLM was unavailable (no key, offline cache miss or every model busy). For the bundled sample only, the parse is taken from the golden fixture so the demo still completes; other artwork reports the step as unavailable. |

---

## Known limitations

Found by the held-out suite (see `data/eval/heldout/RESULTS.md`); always review rows before finalising.

| Limitation | Example from the held-out run |
|---|---|
| The phrase cut out of a long block can be too wide or too narrow | `soya and sesame seeds → REMOVE` (would also drop soya); a whole *Serving Size …* line replaced by `approx. 30`; a bare `6%` instead of `Octinoxate 6%` |
| An edit is not always repeated in every language on a multi-language pack | Ritter Sport: English `ALMONDS (16 %)` updated, German `MANDELN (16 %)` missed |
| Values inside nutrition tables are treated like ingredients | Kölln: *Eiweiß 14 g → 15 g* placed on the wrong text |
| A weight printed in two units is not always rewritten in both | Sunscreen `Net Wt. 2.6 oz (75 g)` → only `75 g → 96 g` |
| Rule-based follow-on changes can misfire or be missed | Heinz: an invented `50% → 48%` complement row; no nutrition-confirm row after a sugar swap |
| OCR quality limits photo-only artwork | small or curved print can be misread; the brief warns *"text comes from OCR — verify values visually"* |
| Live runs depend on Gemini availability | busy models fall back automatically; use `make demo-offline` for demos |

---

## Implementation status

| Component | Status |
|---|---|
| Artwork extraction, unit maths, rule pack | ✅ Implemented |
| LLM gateway (Gemini / Groq, fallback, offline cache) | ✅ Implemented |
| Email parser | ✅ Implemented |
| Ripple engine (rules + AI suggestions) | ✅ Implemented |
| LangGraph agent, sessions, audit log | ✅ Implemented |
| SQLite persistence with Alembic migrations | ✅ Implemented |
| Vision pass (logos, marks, icons, barcode digits), OCR for outlined artwork, content-based panel names | ✅ Implemented |
| Evaluation set (12 cases) | ✅ 12/12 passing |
| Generalisation suite (15 real artworks: supplements, pesticides, product photos; 16 cases) | ✅ 16/16 passing |
| Held-out suite (14 unseen artworks, 18 cases) | 📏 10/18 fully correct at first contact — see [Known limitations](#known-limitations) |
| Locator, content-sheet reader, reconcile (conflicts + questions) | ✅ Implemented |
| Brief assembly (six columns, answers applied, Do-Not-Change groups) and verifier | ✅ Implemented — the whole pipeline runs for real on any artwork + email |
| HTTP routes + SSE streaming | ✅ Implemented |
| Exports (PDF, XLSX, CSV, annotated PNG), finalisation with numbered versions | ✅ Implemented |
| Frontend: upload, live analysis, questions, artwork viewer, review, Do-Not-Change, exports | ✅ Implemented |

---

## Further documentation

- [`docs/CONTRACTS.md`](docs/CONTRACTS.md) — module interfaces, session API, HTTP API and SSE events
- [`ASSUMPTIONS.md`](ASSUMPTIONS.md) — decisions taken where the problem statement is ambiguous
- [`ROADMAP.md`](ROADMAP.md) — scope decisions and what the real sample files contain
