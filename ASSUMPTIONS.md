# Assumptions

Every place where the brief, the spec or the sample files were ambiguous, and the choice we made.
Add a line whenever you make a new one.

| # | Area | Assumption | Why |
|---|---|---|---|
| A1 | Environment | Python 3.12 is used, not the system default 3.15 | PyMuPDF has no wheels for 3.15 yet |
| A2 | Extraction | Text whose line matches dieline vocabulary ("Orientation", "Front panel", "Copy free", "gl1"…) or is set at ≤ 3 pt is treated as a printer/dieline mark, not artwork copy | The sample is a dieline proof with production annotations mixed into the text layer |
| A3 | Panels | Panels are found from fold lines that span ≥ 85% of the page width; the tallest band between folds is the main panel row, with flaps above and below | Generic flat-carton structure; falls back to `unknown` with a warning when no folds are found |
| A4 | Panels | Panel names come from the dieline's own labels ("Front panel", "Principal Display Panel" → front). Narrow columns (< 6% of page width) are glue flaps | Avoids guessing; the spec says to label `unknown` rather than guess |
| A5 | Barcode | A barcode is a cluster of ≥ 15 thin filled vertical bars. Its human-readable digits on the sample are outlined (not live text), so the barcode element carries no digits; the UPC is available from the content sheet | Spec cut: no vision model in round 1 |
| A6 | Units | 1 oz = 28.349523125 g; ounces shown to 2 dp, lb-oz to 1 dp, rounding half up (600 g → 21.16 oz / 1 lb 5.2 oz) | Matches the spec's worked example |
| A7 | Servings | Simplified FDA-style rounding: under 2 → 1 decimal, 2–5 → nearest 0.5, 5 and above → nearest whole; "about" is prefixed when not exact | Exact FDA rules have more edge cases than this prototype needs |
| A8 | Serving size | The sample prints "Serving size 85" with no unit; it is treated as 85 g, but the user is asked to confirm (default: 85 g) | The content sheet itself says the serving size is unclear |
| A9 | Email | The problem statement says "three changes"; the email holds five atomic changes (weight, oil, honey, tagline, barcode). We output five atomic items grouped into themes | Nothing is lost; the UI groups by theme |
| A10 | Sample files | The real hackathon files are committed under `data/samples/` so the demo is repeatable offline | Spec section 14.2 asks for the sample files in the repo |
| A11 | LLM provider | Google Gemini replaces Groq as the default provider (Groq console login failed). Reasoning `gemini-3.5-flash`, light tasks `gemini-3.5-flash-lite`; Groq kept as a backup via `LLM_PROVIDER` | Free tier, no card; one gateway file, so switching back is one `.env` line |
| A12 | LLM availability | When a model is overloaded (429/503) or retired (404), the gateway retries briefly and then falls back through `MODEL_FALLBACKS` (default `gemini-3-flash-preview`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`). The cache records which model answered. A model that times out (`LLM_TIMEOUT_S`, 25 s) is not retried, and a failed model is tried last for the next 5 minutes | During setup most Gemini Flash models returned 503; pinned model names (not `*-latest`) keep cached demo replies consistent |
| A13 | Sugar values | A sweetener change flags EVERY printed sugar figure (Nutrition Facts, back-panel nutrition icons, per-100 g table), each as its own TBD row for the lab | Spec's all-occurrences rule; the original fixture listed only the Nutrition Facts panel |
| A14 | Question ids | Questions use the rule pack's keys (`Q-SERVING`, `Q-SUGARS`…) instead of Q1..Qn | Stable across runs and readable in rows' sources; rows link to them directly |
| A15 | Unmerged stages | Until a teammate's stage is merged, the agent fills it from the golden fixture — only for the bundled sample, and the state lists it in `fallbacks`. Any other artwork gets "this step is not available yet" instead of invented data | Lets the whole flow be demoed and tested now without ever presenting fixture data as real for a user's artwork |
| A16 | Skipped questions | When the user continues without answering, every unanswered question and conflict takes its default, and the brief is built | Spec 5.6: a skipped question never blocks the brief |
| A17 | Database | SQLite for sessions, audit log and agent checkpoints (two files in `data/`), schema managed by Alembic migrations, foreign keys switched on per connection. Everything goes through SQLAlchemy, so another database is a `DB_URL` change later | No server to install or run for the team, the judges or the demo; Postgres was tried and dropped as unnecessary setup for a prototype |
| A18 | Timestamps | Stored in UTC; returned as ISO-8601 with an explicit `+00:00` | SQLite drops timezone info on read; the API must always return the same format |
