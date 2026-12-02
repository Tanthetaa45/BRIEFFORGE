"""
WHAT THIS FILE IS FOR
  Pins every number BriefForge computes: 600 g -> 21.16 oz / 1 lb 5.2 oz, the US net-weight
  statement, weight parsing, mirroring the artwork's '480g' style, servings rounding for several
  serving sizes, copy-length check; and that the ripple rule pack loads with all 13 spec rules.

WHERE IT SITS IN THE WORKFLOW
  make test -> pytest. Guards knowledge/units.py and knowledge/rules.py.

ON THE FRONTEND
  Nothing visible; it guarantees the numbers in the weight / servings rows are right.
"""
import pytest

from app.knowledge import units
from app.knowledge.rules import load_rules


def test_600g_conversions() -> None:
    assert units.oz_string(600) == "21.16 oz"
    assert units.lb_oz_string(600) == "1 lb 5.2 oz"
    assert units.us_net_weight_statement(600) == "NET WT 21.16 OZ (1 LB 5.2 OZ) 600 g"


def test_480g_conversions() -> None:
    assert units.oz_string(480) == "16.93 oz"
    assert units.lb_oz_string(480) == "1 lb 0.9 oz"
    assert units.lb_oz_string(400) is None


def test_parse_weights() -> None:
    ws = units.parse_weights("Net wt 480g / 17 OZ and 1.2 kg")
    assert [(w.value, w.unit) for w in ws] == [(480, "g"), (17, "oz"), (1.2, "kg")]
    assert ws[2].grams == pytest.approx(1200)


def test_format_mirrors_style() -> None:
    assert units.format_grams(600, like="480g") == "600g"
    assert units.format_grams(600, like="480 g") == "600 g"
    assert units.format_grams(600, like="NET WT 480g") == "NET WT 600g"


@pytest.mark.parametrize("net,serving,expected", [
    (600, 85, "about 7 servings per container"),
    (480, 85, "about 6 servings per container"),
    (600, 30, "20 servings per container"),
    (600, 40, "15 servings per container"),
    (600, 150, "4 servings per container"),
    (600, 160, "about 4 servings per container"),  # 3.75 -> 4.0 (nearest 0.5)
    (600, 250, "about 2.5 servings per container"),  # 2.4 -> 2.5
])
def test_servings(net: float, serving: float, expected: str) -> None:
    assert units.servings_string(net, serving) == expected


def test_servings_mirrors_wording() -> None:
    assert units.servings_string(600, 85, like="8 servings per container ") == "about 7 servings per container"


def test_copy_length() -> None:
    old = "Start tapping, swishing & shaking your tail fins!"
    new = "Berry good mornings start with a splash of crunch"
    assert units.pct_longer(old, new) == pytest.approx(0.0, abs=0.05)


def test_rules_load() -> None:
    pack = load_rules()
    ids = {r.id for r in pack.rules}
    for rid in ["R-WEIGHT-01", "R-WEIGHT-02", "R-WEIGHT-03", "R-WEIGHT-04", "R-WEIGHT-05", "R-ING-01", "R-ING-02",
                "R-ING-03", "R-ING-04", "R-ING-05", "R-COPY-01", "R-COPY-02", "R-BAR-01"]:
        assert rid in ids
    assert "sweetener" in pack.classes_of("date syrup")
    assert "oil" in pack.classes_of("sunflower oil only")
    assert "animal" in pack.classes_of("honey")
