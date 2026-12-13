import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import cycle as c

CFG = {"pivot_from": "2009-01", "zigzag_down": 0.25, "zigzag_up": 0.33, "scenarios": [["유지", 0.0], ["감소", -0.25]], "scenario_quarters": 8}


class T(unittest.TestCase):
    def test_quarter_utils(self):
        self.assertEqual(c.q_label(c.q_index("2026Q3")), "2026Q3")
        self.assertEqual(c.q_label(c.month_q("2026-06")), "2026Q2")
        self.assertEqual(c.q_label(c.month_q("2026-07")), "2026Q3")

    def test_yoy_and_ttm(self):
        ops = {i: float(v) for i, v in enumerate([1, 2, 3, 4, 2, 2, 0, 8], start=8000)}
        self.assertAlmostEqual(c.yoy(ops, 8004), 100.0)
        self.assertIsNone(c.yoy(ops, 8003))
        ops[8002] = -1
        self.assertIsNone(c.yoy(ops, 8006))            # 적자 기저는 증가율을 내지 않는다
        self.assertEqual(c.ttm(ops, 8007), 12.0)

    def test_zigzag(self):
        m = [("2020-01", 100), ("2020-02", 150), ("2020-03", 120), ("2020-04", 100), ("2020-05", 90), ("2020-06", 125), ("2020-07", 110)]
        piv, live = c.zigzag(m, 0.25, 0.33)
        self.assertEqual(piv, [("H", "2020-02", 150), ("L", "2020-05", 90)])
        self.assertEqual(live[0], "H")

    def test_phase(self):
        self.assertEqual(c.phase_of(50, 80, None)[0], "ACCEL")
        self.assertEqual(c.phase_of(1800, 780, 540)[0], "DECEL")
        self.assertEqual(c.phase_of(-20, -50, None)[0], "CONTRACT")
        self.assertEqual(c.phase_of(-90, -60, None)[0], "RECOVER")
        self.assertEqual(c.phase_of(50, 80, 60)[0], "DECEL")     # 다음 분기 추정이 꺾이면 감속

    def test_parsers(self):
        d = {"financeInfo": {"trTitleList": [{"key": "202609", "isConsensus": "N"}, {"key": "202612", "isConsensus": "Y"}],
                             "rowList": [{"title": "영업이익", "columns": {"202609": {"value": "1,074,405"}, "202612": {"value": "1,290,364"}, "x": {"value": "-"}}}]}}
        self.assertEqual(c.parse_naver_quarter(d), ({"2026Q3": 107.44}, {"2026Q4": 129.04}))
        self.assertEqual(c.parse_krw("1,049조 4,070억"), 1049.407e12)

    def test_merge_and_analyze(self):
        seed = {"start": "2009Q1", "op": [1, 1, 1, 1, 2, 2, 2, 2, 3, 4, 5, 4, 2, 1, 1, 2, 4, 6]}
        ops = c.merge_history(seed, {"2013Q3": 7.0}, {})
        self.assertEqual(ops[c.q_index("2013Q3")], 7.0)
        monthly = [(f"{2009 + k // 12}-{k % 12 + 1:02d}", p) for k, p in enumerate(
            [10] * 12 + [12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34] + [36, 38, 40, 36, 30, 26, 24, 22, 20, 20, 21, 22] + [24, 28, 30, 32, 34, 36, 38, 40, 42, 44, 46, 48] + [50] * 9)]
        a = c.analyze(ops, {c.q_index("2013Q4"): 7.5}, monthly, 50.0, 1e12, CFG)
        self.assertEqual([r["kind"] for r in a["pivots"]], ["H", "L"])
        self.assertEqual(a["last_q"], "2013Q3"); self.assertEqual(a["est_q"], ["2013Q4"])
        self.assertTrue(a["mult_now"] > 0 and a["scenarios"][0]["fwd4"] == 30.0)
        msg = c.build_message(a, 50.0, -1.2, "12/14(월)", "https://x")
        self.assertIn("삼성전자 영업이익 사이클", msg); self.assertNotIn("None", msg)

    def test_state_only_moves_on_phase_or_quarter(self):
        self.assertEqual(c.phase_of(1800, 780, 540)[0], c.phase_of(1800, 780, 500)[0])


if __name__ == "__main__":
    unittest.main()
