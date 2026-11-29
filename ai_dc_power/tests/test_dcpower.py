"""ai_dc_power 단위 테스트 — 네트워크·matplotlib 없이 합성 CSV 로 판정 규칙을 고정한다."""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dcpower as D  # noqa: E402

TL = """Data center,Date,Construction status,IT power (MW)
A,2025-06-01,x,0
A,2026-03-01,x,100
A,2027-01-01,x,300
B,2025-01-01,x,50
B,2025-12-01,x,200
C,2026-05-01,x,0
C,2026-12-15,x,400
D,2026-01-01,x,80
E,2026-01-01,x,
"""
SITES = """Name,Country,Owner
A,United States,Meta #confident
B,United States,Google
C,United States,"Oracle #likely, OpenAI"
D,China,X
E,United States,Y
"""
CFG = {"country": "United States", "cohort_years": [2026, 2030], "base_date": "2026-01-01", "horizon_days": 90,
       "delay_days": 28, "capacity_change_pct": 5, "reach_levels": [50, 75, 100],
       "urls": {"page": "https://epoch.ai/data/frontier-data-centers"}, "pages_url": "https://example.org/ai-dc-power/"}
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def coh():
    tl, st = D.parse_timelines(TL), D.parse_sites(SITES)
    return D.cohort(D.summarize(tl, st, "United States"), (2026, 2030))


class Calc(unittest.TestCase):
    def test_step_value(self):
        pts = D.parse_timelines(TL)["A"]
        self.assertEqual(D.value_at(pts, date(2026, 2, 28)), 0)
        self.assertEqual(D.value_at(pts, date(2026, 3, 1)), 100)
        self.assertEqual(D.value_at(pts, date(2027, 6, 1)), 300)

    def test_cohort_and_ratio(self):
        c = coh()
        self.assertEqual(set(c), {"A", "C"})                     # B 는 2025 완공, D 는 미국 외, E 는 전력 0
        now, plan = D.totals(c, date(2026, 11, 30))
        self.assertEqual((now, plan), (100, 700))
        self.assertAlmostEqual(D.pct(*D.totals(c, date(2026, 12, 15))), 500 / 700 * 100)

    def test_reach(self):
        s = D.step_series(coh(), date(2026, 1, 1), date(2030, 12, 31))
        r = D.reach_dates(s, date(2026, 11, 30), [50, 75, 100])
        self.assertEqual(r, {"50": "2026-12", "75": "2027-01", "100": "2027-01"})
        self.assertEqual(D.reach_dates(s, date(2027, 2, 1), [50])["50"], "도달")

    def test_owner(self):
        self.assertEqual(D.clean_owner("Oracle #likely, OpenAI"), "Oracle")
        self.assertEqual(D.parse_sites(SITES)["A"]["owner"], "Meta")

    def test_diff_versions(self):
        old = {"A": [300, "2027-01-01", True], "C": [400, "2026-12-15", True], "B": [200, "2025-12-01", False]}
        new = {"A": [300, "2027-04-01", True], "C": [440, "2026-12-15", True], "B": [200, "2025-12-01", False],
               "F": [100, "2028-01-01", True]}
        kinds = {(c["kind"], c["name"]) for c in D.diff_versions(old, new, 28, 5)}
        self.assertEqual(kinds, {("delay", "A"), ("capacity", "C"), ("added", "F")})

    def test_message(self):
        ctx = {"today": date(2026, 12, 1), "ratio": 35.2, "prev": {"date": "2026-11-30", "ratio": 34.4, "plan_mw": 700, "n": 2},
               "now_mw": 250, "plan_mw": 700, "n": 2, "contrib": [("C", 150.0)], "projected": {"C"}, "changes": [],
               "reach": {"50": "2027-08"}, "next90": 300, "base_pp": 20.0, "pages_url": "https://x/", "epoch_updated": None}
        m = D.build_message(ctx)
        self.assertIn("전일 34.4%, +0.8%p", m)
        self.assertIn("가동 +150 MW — C +150(예정일 도래)", m)
        self.assertIn("50% 도달 예정 2027-08", m)
        self.assertIsNone(EMOJI.search(m))
        first = D.build_message(ctx | {"prev": None, "contrib": []})
        self.assertIn("첫 집계", first)


class RunDays(unittest.TestCase):
    """run() 을 며칠 돌려 state 가 '숫자 변화·새 일정 변화'에만 바뀌는지 본다."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved = D.DATA, D.DOCS
        D.DATA, D.DOCS = os.path.join(self.tmp, "data"), os.path.join(self.tmp, "docs")

    def tearDown(self):
        D.DATA, D.DOCS = self.saved
        shutil.rmtree(self.tmp, True)

    def day(self, iso, tl=TL):
        return D.run(CFG, tl, SITES, "", datetime.fromisoformat(iso + "T07:45").replace(tzinfo=D.KST), render=False)

    def test_state_only_moves_on_change(self):
        d1 = self.day("2026-11-30")
        d2 = self.day("2026-12-01")
        self.assertEqual(d1["state"], d2["state"])               # 숫자도 일정도 그대로 → 안 보냄
        d3 = self.day("2026-12-15")
        self.assertNotEqual(d2["state"], d3["state"])            # C 가동 → 가동률 변화
        self.assertIn("가동 +400 MW", d3["message"])
        tl2 = TL.replace("A,2027-01-01,x,300", "A,2027-04-01,x,300")   # Epoch 새 판: A 완공 3개월 지연
        d4 = self.day("2026-12-16", tl2)
        self.assertNotEqual(d3["state"], d4["state"])            # 숫자 같아도 일정 변화 판은 보냄
        self.assertIn("지연 1", d4["message"])
        d5 = self.day("2026-12-17", tl2)
        self.assertEqual(d4["state"], d5["state"])               # 다음 날 같은 판이면 다시 안 보냄
        self.assertNotIn("지연", d5["message"])

    def test_same_day_rerun_keeps_baseline(self):
        self.day("2026-12-14")
        a = self.day("2026-12-15")
        b = self.day("2026-12-15")
        self.assertEqual(a["message"], b["message"])
        with open(os.path.join(D.DATA, "history.json"), encoding="utf-8") as f:
            hist = json.load(f)
        self.assertEqual([h["date"] for h in hist], ["2026-12-14", "2026-12-15"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
