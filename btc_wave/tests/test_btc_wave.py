"""BTC 파동: 코스피 모듈 위에 얹은 보정 규칙(B파 재선정 · 4파 하향 이탈 0점 · 지지 후보 거르기)의 오프라인 검사."""
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import btc_wave as B  # noqa: E402


def frame(closes):
    idx = pd.date_range("2020-01-02", periods=len(closes), freq="7D")
    return pd.DataFrame({"Open": closes, "High": [c * 1.02 for c in closes], "Low": [c * 0.98 for c in closes], "Close": closes}, index=idx)


class RulesTest(unittest.TestCase):
    def test_params(self):
        self.assertEqual((B.W.ZZ_PCT, B.W.PEAK_WIN, B.W.BASE_WIN), (0.25, 130, 170))
        self.assertIsNone(B.W.find_analogs(None, None))

    def test_b_is_highest_between_a_and_c(self):
        # 고점 100 → A 60 → 반등 80 → 56 → 더 높은 반등 86 → C 40
        px = [100, 90, 70, 60, 70, 80, 66, 56, 70, 86, 70, 50, 40, 44]
        df = frame(px)
        imp = {"5": {"i": 0, "p": 102.0}}
        res = B.track_abc(df, imp, 0.25)
        self.assertEqual(res["stage"], "C")
        self.assertAlmostEqual(res["B"]["p"], 86 * 1.02)
        self.assertLess(res["A"]["k"], res["B"]["k"])
        self.assertLess(res["B"]["k"], res["C"]["k"])

    def test_wave4_break_scores_zero(self):
        B._score_items, keep = (lambda o: [{"group": "가격", "max": 10, "pts": 10.0, "light": "🟢", "text": "4파 저점 74,409 (-36.4%)"}]), B._score_items
        try:
            it = B.score_items({"price": 47000.0, "impulse": {"valid": True, "4": {"p": 74409.0}}})
        finally:
            B._score_items = keep
        self.assertEqual(it[0]["pts"], 0.0)
        self.assertIn("하향 이탈", it[0]["text"])

    def test_cycles_use_closes(self):
        px = [10 + i for i in range(300)]
        df = frame(px)
        cy = B.cycles(df, {"5": {"i": 299, "p": 320.0}})
        self.assertEqual(cy["weeks_since"], 0)
        self.assertEqual(cy["dd_now"], 0.0)


if __name__ == "__main__":
    unittest.main()
