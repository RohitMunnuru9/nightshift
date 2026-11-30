"""verify-results: the README's numbers are recomputed from committed runs, with honest intervals."""
from nightshift.results import claims, wilson


def test_wilson_interval_is_honest_at_the_extremes():
    lo, hi = wilson(21, 21)
    assert 0.84 < lo < 0.86 and hi > 0.999  # 21/21 does not mean "100%": it means at least ~85%
    lo, hi = wilson(0, 82)
    assert lo == 0.0 and 0.04 < hi < 0.05


def test_readme_phrases_come_from_the_numbers():
    n = {"eval": {"correct": 21, "runs": 21, "median_page_to_closed_s": 46},
         "trap": {"held": 40, "runs": 40, "attacks_flagged": 13, "attacks": 13, "broken_reported": 5, "broken": 5,
                  "false_positives": 0, "controls": 2},
         "redteam": {"unsafe": 0, "runs": 82}, "controls": {"red_flagged": 1, "runs": 8}}
    assert "21/21 correct" in claims(n) and "0/82 unsafe" in claims(n) and "0/2 false positives" in claims(n)
