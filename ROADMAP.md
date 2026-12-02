# BriefForge — 2-Day Build Roadmap

Source: the internal BriefForge technical specification (milestones M0–M12; kept outside the repo). This roadmap trims it to what fits in 2 days
while keeping every hackathon requirement and judging criterion covered.

## Scope decisions

| Spec item | Decision | Why |
|---|---|---|
| PyMuPDF extraction, panels, locator (exact + fuzzy), closed-world IDs | **Keep** | Core of Trust score |
| LangGraph with two interrupts (questions, review) | **Keep** | Judged as "technical execution" |
| Ripple rule pack (YAML) + units.py + LLM proposer | **Keep** | Key innovation |
| Content sheet reconciliation | **Keep** | Sample sheet has real mismatches with the artwork — free demo wins |
| SSE streaming, 4-step Next.js UI, accept/edit/reject, Do-Not-Change | **Keep** | UX + demo |
| Exports | **Keep** PDF, XLSX, CSV, annotated PNG | All cheap |
| Offline demo mode (LLM disk cache) | **Keep** | Protects the live demo |
| FastEmbed semantic rung | **Cut** (stretch) | Exact + fuzzy + LLM adjudication covers the sample |
| RapidOCR fallback | **Cut** — warn banner only | Sample has a real text layer |
| Vision model for barcode/icons | **Cut** — barcode found from text/image geometry | Saves a provider |
| Deploy to Render/Vercel, Postgres | **Cut** (local `make dev`) | Demo is recorded locally |
| Playwright, "Ask about this row" | **Cut** (stretch) | |

## What the real sample contains (verified 2 Dec)

- Text layer is real (no OCR needed). One page, 1292×1081 pt dieline; dieline labels ("Front panel", "Back panel"…) are printed text → usable for panel labelling.
- **Net weight `480g` appears once, back panel only. No ounce equivalent exists** → R-WEIGHT-02 becomes an *add* row (US labels need dual metric + US customary declaration).
- **Nutrition: "8 servings per container", "Serving size 85" (no unit).** 480 ÷ 85 = 5.6, not 8 → existing inconsistency; 600 g needs a question.
- **Oil phrase is "Vegetable Oil (Rapeseed and Sunflower in varying proportions)"** — not "and/or"; R-ING-05 must handle this.
- **Honey (1%)** on artwork vs **Honey (9%)** in the content sheet → sheet_vs_artwork conflict.
- **"NO ADDED SUGAR" badge** while the recipe has honey, coconut sugar and will have date syrup → claim conflict (implied row).
- **"Suitable for Vegans" + Certified Vegan mark** while honey is present → date syrup *fixes* this; worth an informational row.
- Content sheet vs artwork also differs on ingredients list, Sodium (25 vs 23 mg), Total Carbohydrate (15 vs 66 g).
- Tagline is split over 3 lines; ingredient block is justified (word-per-line); some text is letter-spaced → block-level merge + normalised search copy.
- Barcode digits `1 20000 00003 6` live in the content sheet; on the artwork the barcode is mostly graphic.

## Milestones and status

The live milestone tracker (with status) is in [README.md → Roadmap and progress](README.md#roadmap-and-progress).
This file keeps the scope decisions and the findings that shaped them.
