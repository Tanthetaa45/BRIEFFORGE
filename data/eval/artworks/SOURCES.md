<!--
WHAT THIS FILE IS FOR
  Where each test artwork in data/eval/artworks/ came from, what was changed, and its licence.
WHERE IT SITS IN THE WORKFLOW
  Read by people only. The PDFs are used by `make eval-artworks` (cases.yaml in this folder).
ON THE FRONTEND
  Nothing.
-->
# Test artworks: sources and licences

Real packaging found online, used only to test that BriefForge generalises beyond the Dancing Fish
sample. `raw/` holds the original downloads (not committed); the PDFs here were built from them
(page subsets, or photos wrapped one per page) and are otherwise unmodified.

| File | Source | What it tests | Licence / status |
|---|---|---|---|
| supp_herbal.pdf | NIH Dietary Supplement Label Database, label 76926 (api.ods.od.nih.gov/dsld/s3/pdf/76926.pdf) | flat supplement label | US government database of public label images |
| supp_liver.pdf | DSLD label 182416 | flat label, small type | same |
| supp_fatburner.pdf | DSLD label 203349 | control characters, claims list | same |
| supp_lifeext.pdf | DSLD label 214501 | vertical letter-spaced heading, g/lb/oz statement | same |
| supp_multi.pdf | DSLD label 232820 | per-letter tracked heading, dense facts panel | same |
| epa_permethrin.pdf | EPA Pesticide Product Label System, 53883-73 (2025), label pages 3–6 | multi-page label, composition totalling 100% | US EPA public record |
| epa_ep152.pdf | EPA PPLS 101563-358 (2026), label pages 2–5 | multi-page label, address block | US EPA public record |
| epa_dursban_scan.pdf | EPA PPLS 62719-351 (2000), pages 3–5 | 2000-era scan with OCR-garbled text layer | US EPA public record |
| epa_lambda_scan.pdf | EPA PPLS 86461-15 (2011), pages 3–6 | scanned bilingual (EN/ES) signal words | US EPA public record |
| photo_cheerios.pdf | Open Food Facts product 0016000275287 (front / ingredients / nutrition photos) | photo only → OCR; lb-oz-g statement | CC BY-SA 3.0, Open Food Facts contributors |
| photo_cola.pdf | Open Food Facts 5449000000996 | photo rotated 90° | CC BY-SA 3.0 |
| photo_prince.pdf | Open Food Facts 7622210449283 | French copy | CC BY-SA 3.0 |
| photo_cruesli.pdf | Open Food Facts 3168930010265 | French copy, percentages | CC BY-SA 3.0 |
| photo_pringles.pdf | Open Food Facts 0038000138416 | tiny bilingual EN/ES ingredient lists | CC BY-SA 3.0 |
| photo_nutella.pdf | Open Food Facts 3017620422003 | small print on a jar photo | CC BY-SA 3.0 |

EPA cover letters (which name individual officials and contacts) were deliberately left out: only label
pages were kept. Brand names and trademarks belong to their owners; the files are used for testing only.
Before committing the photo PDFs, keep this attribution with them (CC BY-SA requires it).
