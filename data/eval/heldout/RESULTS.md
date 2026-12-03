# Held-out suite — first-contact results (run 1, live, before any fix)

Expectations frozen in `MANIFEST.sha256` before this run. Raw output: `run1_output.txt`.

| Measure | Score |
|---|---|
| Automated checks (`cases.yaml`) | 13/18 cases · 24/29 checks (72%) |
| Briefs fully correct, every row read by hand | **10/18 (56%)** |
| Requested changes with a fully correct row | 14/21 (67%) |
| Requested changes placed on the right element | 19/21 (90%) |

Hand review found 3 briefs the checks passed but a person would reject (checks too loose): supp-bcomplex-count,
supp-seditol-warning, food-lindt-allergen.

| Case | Verdict | What went wrong |
|---|---|---|
| otc-claritin-count | correct | (element label says "Net weight statement" for a capsule count — cosmetic) |
| otc-claritin-inactive, otc-sanitizer-size, otc-sanitizer-storage, otc-motrin-dose, otc-motrin-flavor | correct | |
| food-pesto-percent, food-bueno-fr, food-haribo-it, beauty-nivea-bht | correct | |
| otc-sunscreen-actives | partial | current is a bare "6%", not "Octinoxate 6%" |
| otc-sunscreen-weight | wrong | "75 g -> 96 g" only; the printed "2.6 oz" would be left stale |
| supp-bcomplex-count | wrong | whole "Serving Size … approx. 22" line replaced by "approx. 30" |
| supp-seditol-warning | wrong | current is the Suggested Usage block, not "Not intended for children." |
| food-lindt-allergen | wrong | "soya and sesame seeds -> REMOVE" would also delete soya |
| food-heinz-recipe | wrong | invented "Complementary percentage 50% -> 48%"; no nutrition-confirm row after the sugar swap |
| food-rittersport-almonds | wrong | "ALMONDS (16 %) -> 18%" drops the name; German MANDELN list not updated |
| food-koelln-protein | wrong | nutrition value treated as an ingredient; wrong element ("100% Vollkorn-Hafer") |

Failure classes: phrase span too wide or too narrow (5), multi-language / nutrition-table values (2),
dual-unit weight (1), implied-rule false positive / miss (1).
