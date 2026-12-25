import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import milestones as ms

CFG = {
  "milestones": [
    {"id":"narrative","axis":"narrative","label":"①","rule":"r","threshold":3.0},
    {"id":"diffusion","axis":"narrative","label":"②","rule":"r","threshold":2.0},
    {"id":"revenue","axis":"realization","label":"③","rule":"r",
     "abs_threshold":0.25,"persistence":3,"window":4},
    {"id":"bottleneck","axis":"realization","label":"④","rule":"r","gap_threshold":0.10},
    {"id":"margin","axis":"realization","label":"⑤","rule":"r","threshold":0.03},
    {"id":"rerating","axis":"price","label":"⑥","rule":"r","threshold":0.20},
  ],
  "axes":{"narrative":{"label":"서사","total":2},
          "realization":{"label":"실현","total":3},
          "price":{"label":"가격","total":1}},
  "reference_timeline":{"narrative":"2023Q1"},
  "alerts":{"watch_gap_quarters":6,"decoupling_corr":0.35},
}

def narr(base, recent, sb=5, sr=12):
    qs=[f"{y}Q{q}" for y in (2023,2024,2025) for q in (1,2,3,4)]
    return {q:{"hits": base if i<8 else recent, "sic_n": sb if i<8 else sr}
            for i,q in enumerate(qs)}

def series(vals, start="2023Q1"):
    o,q={},start
    for v in vals: o[q]=v; q=ms.qshift(q,1)
    return o

def real(rev, inv=None, oi=None):
    d={"A":{"revenue":series(rev)},"B":{"revenue":series(rev)}}
    if inv:
        for k in d: d[k]["inventory"]=series(inv)
    if oi:
        for k in d: d[k]["operating_income"]=series(oi)
    return d


class TestHelpers(unittest.TestCase):
    def test_qshift_wraps(self):
        self.assertEqual(ms.qshift("2024Q4",1),"2025Q1")
        self.assertEqual(ms.qshift("2024Q1",-4),"2023Q1")
    def test_yoy_needs_prior_year(self):
        y=ms.yoy(series([100]*4+[150]*4))
        self.assertNotIn("2023Q1",y); self.assertAlmostEqual(y["2024Q1"],0.5)


class TestPersistence(unittest.TestCase):
    """메타버스는 단일 분기로는 통과했으나 지속성으로는 통과 못했다."""
    def test_spiky_growth_fails(self):
        # 매출 패턴: 급등 → 정체 반복 (메타버스형)
        vals=[100]*4+[200,110,110,205]      # YoY: +100%,+10%,+10%,+105% → 4중 2회
        r=ms.evaluate(CFG, narr(10,100), real(vals), {})
        rev=[m for m in r if m["id"]=="revenue"][0]
        self.assertEqual(rev["status"], ms.FAIL)
        self.assertIn("2회", rev["note"])

    def test_sustained_growth_passes(self):
        vals=[100]*4+[140,140,140,140]      # 4중 4회
        r=ms.evaluate(CFG, narr(10,100), real(vals), {})
        self.assertEqual([m for m in r if m["id"]=="revenue"][0]["status"], ms.PASS)

    def test_bottleneck_gated(self):
        flat=[100]*4+[105]*4; surge=[100]*4+[300]*4
        r=ms.evaluate(CFG, narr(10,100), real(flat,surge), {})
        b=[m for m in r if m["id"]=="bottleneck"][0]
        self.assertEqual(b["status"], ms.UNKNOWN)
        self.assertIn("구분 불가", b["note"])

    def test_bottleneck_means_sales_outrun_inventory(self):
        """2026-12-25 방향 교정: 재고가 매출보다 빨리 늘면 병목이 아니라 적체다."""
        def step(inv):
            r=ms.evaluate(CFG, narr(10,100), real([100]*4+[140]*4, inv), {})
            return [(m["status"],m["current"]) for m in r if m["id"]=="bottleneck"][0]
        self.assertEqual(step([100]*4+[120]*4), (ms.PASS, 0.2))
        self.assertEqual(step([100]*4+[135]*4), (ms.FAIL, 0.05))
        self.assertEqual(step([100]*4+[300]*4), (ms.FAIL, -1.6))


class TestAxes(unittest.TestCase):
    def test_narrative_led_regime(self):
        r=ms.evaluate(CFG, narr(10,100), real([100]*8), {"2025Q1":-0.1})
        s=ms.axis_summary(r, CFG)
        self.assertEqual(s["narrative"]["passed"], 2)
        self.assertEqual(s["realization"]["passed"], 0)
        self.assertEqual(s["gap"], 1.0)
        self.assertEqual(s["regime"], "NARRATIVE_LED")

    def test_realization_led_regime(self):
        """서사는 잠잠한데 실적이 먼저 나오는 구간 — 가장 좋은 자리."""
        r=ms.evaluate(CFG, narr(100,110,10,11), real([100]*4+[140]*4), {"2025Q1":0.0})
        s=ms.axis_summary(r, CFG)
        self.assertEqual(s["narrative"]["passed"], 0)
        self.assertEqual(s["realization"]["passed"], 1)
        self.assertEqual(s["regime"], "REALIZATION_LED")

    def test_balanced_regime(self):
        # 서사 1/2(0.50) vs 실현 1/3(0.33) → 격차 +0.17 → 균형
        r=ms.evaluate(CFG, narr(10,100,10,11), real([100]*4+[140]*4), {"2025Q1":0.0})
        s=ms.axis_summary(r, CFG)
        self.assertEqual(s["narrative"]["passed"], 1)
        self.assertEqual(s["realization"]["passed"], 1)
        self.assertEqual(s["regime"], "BALANCED")

    def test_axis_totals_fixed(self):
        r=ms.evaluate(CFG, narr(10,100), {}, {})
        s=ms.axis_summary(r, CFG)
        self.assertEqual(s["realization"]["total"], 3)
        self.assertEqual(s["price"]["total"], 1)


class TestAlert(unittest.TestCase):
    def test_escalates_with_streak(self):
        s={"regime":"NARRATIVE_LED","gap":1.0}
        self.assertEqual(ms.gap_alert(s,[{"regime":"NARRATIVE_LED"}]*3,CFG)["level"],"INFO")
        a=ms.gap_alert(s,[{"regime":"NARRATIVE_LED"}]*8,CFG)
        self.assertEqual(a["level"],"WARN"); self.assertIn("메타버스", a["text"])

    def test_no_alert_when_balanced(self):
        self.assertIsNone(ms.gap_alert({"regime":"BALANCED"},[],CFG))


if __name__ == "__main__":
    unittest.main()


class TestWatchlist(unittest.TestCase):
    """스크리너의 방향성 버그는 조용히 상위권을 오염시키므로 반드시 고정한다."""
    def setUp(self):
        from core import watchlist as W
        self.W = W

    def test_rank_pct_best_gets_one(self):
        r = self.W.rank_pct({"a": 1.0, "b": 5.0, "c": 3.0})
        self.assertEqual(r["b"], 1.0)   # 값이 클수록 좋다 → 최고값이 1.0
        self.assertEqual(r["a"], 0.0)

    def test_rank_pct_lower_is_better(self):
        r = self.W.rank_pct({"a": 1.0, "b": 5.0}, higher_is_better=False)
        self.assertEqual(r["a"], 1.0)

    def test_rank_pct_ignores_none(self):
        r = self.W.rank_pct({"a": None, "b": 2.0, "c": 4.0})
        self.assertNotIn("a", r)
        self.assertEqual(len(r), 2)

    def test_score_universe_filter(self):
        comp = {"x": {"AAA": 1.0, "ETF1": 1.0}}
        out = self.W.score(comp, {"x": 1.0}, universe=["AAA"])
        self.assertIn("AAA", out)
        self.assertNotIn("ETF1", out)   # ETF 가 종목 순위에 섞이면 안 된다

    def test_score_drops_low_coverage(self):
        comp = {"a": {"T": 1.0}}
        out = self.W.score(comp, {"a": 0.3, "b": 0.7}, min_coverage=0.6)
        self.assertNotIn("T", out)      # 근거 부족은 순위에서 제외

    def test_correlation_needs_samples(self):
        self.assertIsNone(self.W.correlation([0.1] * 3, [0.2] * 3))

    def test_short_history_has_no_correlation_basis(self):
        """returns() 의 0 채움 때문에 신규 상장주가 '독립적'으로 보이면 안 된다."""
        q = lambda n: {f"{2020 + i // 4}Q{i % 4 + 1}": 1.0 + i for i in range(n)}
        self.assertFalse(self.W.enough_history(q(4)))   # AGLT: 4분기뿐
        self.assertFalse(self.W.enough_history(q(8)))   # 수익률 7개
        self.assertTrue(self.W.enough_history(q(9)))    # 수익률 8개


class TestPurityCache(unittest.TestCase):
    """2026-12-25: CIK 를 바로잡아도 캐시에 남은 다른 회사 값이 계속 쓰일 수 있었다."""
    def setUp(self):
        import tempfile
        from core import watchlist as W
        self.W, self.calls = W, []
        self.path = os.path.join(tempfile.mkdtemp(), "purity.json")
        self._orig, self._sleep = W._edgar, W.time.sleep
        W._edgar = lambda term, cik, s, e: self.calls.append(cik) or (10 if term == "the" else 5)
        W.time.sleep = lambda s: None

    def tearDown(self):
        self.W._edgar, self.W.time.sleep = self._orig, self._sleep

    def _run(self, ciks):
        self.calls.clear()
        return self.W.purity(ciks, ["robot"], "2024-01-01", "2026-08-31", self.path)[0]

    def test_same_cik_uses_cache(self):
        self._run({"SERV": "1"})
        self._run({"SERV": "1"})
        self.assertEqual(self.calls, [])

    def test_changed_cik_refetches(self):
        self._run({"SERV": "1"})
        self._run({"SERV": "2"})
        self.assertEqual(set(self.calls), {"2"})

    def test_removed_ticker_not_returned(self):
        self._run({"SERV": "1", "IRBT": "9"})
        self.assertEqual(set(self._run({"SERV": "1"})), {"SERV"})


class TestCikConsistency(unittest.TestCase):
    def test_both_configs_agree(self):
        """같은 종목의 CIK 가 두 설정 파일에서 어긋나면 안 된다."""
        import yaml
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        load = lambda n: yaml.safe_load(open(os.path.join(base, "config", n), encoding="utf-8"))
        pure, stocks = load("cycle.yaml")["baskets"]["pure"]["ciks"], load("watchlist.yaml")["stocks"]
        for ticker, cik in pure.items():
            self.assertEqual(stocks[ticker], cik, ticker)
        self.assertEqual(len(set(stocks.values())), len(stocks))


class TestRevenueTag(unittest.TestCase):
    """2026-12-25: 태그를 바꾼 회사(NVDA·TER)는 옛 태그의 2020년 매출로 채점되고 있었다."""
    def test_prefers_tag_with_latest_quarter(self):
        from core import realization as R
        def rows(year, n):
            ends = [("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31")]
            return {"units": {"USD": [
                {"start": f"{year + i // 4}-{ends[i % 4][0]}", "end": f"{year + i // 4}-{ends[i % 4][1]}",
                 "val": 100 + i, "filed": f"{year + i // 4}-12-31"} for i in range(n)]}}
        old, new = R.CONCEPTS["revenue"][0], R.CONCEPTS["revenue"][1]
        orig = R.fetch_json
        def fake(url, headers=None):
            if f"/{old}.json" in url:
                return rows(2018, 12)
            if f"/{new}.json" in url:
                return rows(2024, 8)
            raise RuntimeError("404")
        R.fetch_json = fake
        try:
            self.assertEqual(max(R.concept_series("1", "revenue")), "2025Q4")
        finally:
            R.fetch_json = orig


class TestFourthQuarter(unittest.TestCase):
    """2026-12-25: 10-K 에는 4분기가 따로 없어 '최근 4분기'가 실제로는 한 분기씩 건너뛰고 있었다."""
    Q = [("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"), ("2025-07-01", "2025-09-30")]
    YEAR = {"2025-12-31": ("2026-02-20", 100.0, "2025-01-01")}

    def setUp(self):
        from core import realization as R
        self.R = R
        self.facts = [("2025-11-01", v, s, e) for v, (s, e) in zip((20.0, 24.0, 26.0), self.Q)]

    def test_annual_minus_three_quarters(self):
        self.assertEqual(self.R.fourth_quarters(self.facts, self.YEAR, False), {"2025Q4": 30.0})

    def test_needs_all_three_quarters(self):
        self.assertEqual(self.R.fourth_quarters(self.facts[:2], self.YEAR, False), {})

    def test_ignores_quarters_restated_after_the_annual_report(self):
        restated = self.facts + [("2026-05-01", 5.0, *self.Q[0])]
        self.assertEqual(self.R.fourth_quarters(restated, self.YEAR, False), {"2025Q4": 30.0})

    def test_negative_only_for_income(self):
        year = {"2025-12-31": ("2026-02-20", 60.0, "2025-01-01")}
        self.assertEqual(self.R.fourth_quarters(self.facts, year, False), {})
        self.assertEqual(self.R.fourth_quarters(self.facts, year, True), {"2025Q4": -10.0})

    def test_same_fiscal_quarter_same_label(self):
        """분기 말이 며칠 넘어가도 같은 분기로 봐야 전년 비교가 맞는다."""
        for a, b in (("2025-09-27", "2026-10-03"), ("2025-06-28", "2026-07-04"), ("2025-12-31", "2027-01-02")):
            self.assertEqual(self.R._quarter(a)[4:], self.R._quarter(b)[4:])
        self.assertEqual(self.R._quarter("2026-06-30"), "2026Q2")
        self.assertEqual(self.R._quarter("2026-09-26"), "2026Q3")

    def test_reported_fourth_quarter_wins(self):
        rows = [{"start": s, "end": e, "val": v, "filed": f} for f, v, s, e in self.facts]
        rows += [{"start": "2025-10-01", "end": "2025-12-31", "val": 31.0, "filed": "2026-02-20"},
                 {"start": "2025-01-01", "end": "2025-12-31", "val": 100.0, "filed": "2026-02-20"},
                 {"start": "2024-07-01", "end": "2024-09-30", "val": 1.0, "filed": "2024-11-01"},
                 {"start": "2024-10-01", "end": "2024-12-31", "val": 1.0, "filed": "2025-02-01"}]
        orig = self.R.fetch_json
        self.R.fetch_json = lambda url, headers=None: {"units": {"USD": rows}}
        try:
            self.assertEqual(self.R.concept_series("1", "revenue")["2025Q4"], 31.0)
        finally:
            self.R.fetch_json = orig


class TestMargin(unittest.TestCase):
    """2026-12-25: 바스켓 중앙값끼리 빼면 실적이 나온 회사 구성이 바뀐 것까지 마진 변화로 잡혔다."""
    @staticmethod
    def _co(margins, start="2025Q1"):
        return {"revenue": series([100.0] * len(margins), start), "operating_income": series([m * 100 for m in margins], start)}

    def _step(self, data):
        return [m for m in ms.evaluate(CFG, narr(10, 100), data, {}) if m["id"] == "margin"][0]

    def test_compares_each_company_with_itself(self):
        data = {"SYM": self._co([-.02, -.02, -.02, -.02, .07]), "SERV": self._co([-50.0, -50.0, -50.0, -50.0, -21.0]),
                "RR": self._co([-4.0, -4.0, -4.0, -4.0])}            # 최근 분기 실적이 아직 없는 회사
        m = self._step(data)
        self.assertEqual((m["status"], m["current"]), (ms.PASS, 0.09))
        self.assertIn("2개사", m["note"])

    def test_two_companies_use_the_lower_one(self):
        data = {"A": self._co([0, 0, 0, 0, -.10]), "B": self._co([-50.0, 0, 0, 0, -20.0])}
        self.assertEqual((self._step(data)["status"], self._step(data)["current"]), (ms.FAIL, -0.1))

    def test_needs_two_companies(self):
        self.assertEqual(self._step({"A": self._co([0, 0, 0, 0, .5])})["status"], ms.UNKNOWN)
