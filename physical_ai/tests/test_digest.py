# -*- coding: utf-8 -*-
"""전략채널 주간 브리프 규격 테스트."""
import io
import json
import os
import re
import sys
import unittest

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(BASE, "scripts"))
import run  # noqa: E402

SNAP = os.path.join(BASE, "..", "docs", "physical-ai", "data", "latest.json")


class TestDigestCap(unittest.TestCase):
    def _report(self):
        return json.load(io.open(SNAP, encoding="utf-8"))

    def test_digest_never_exceeds_cap(self):
        t = re.sub(r"<[^>]+>", "", run.render_digest(self._report(), "https://x/"))
        self.assertLessEqual(len(t), run.DIGEST_CAP)

    def test_regime_is_human_text_not_enum(self):
        out = run.render_digest(self._report(), "")
        self.assertNotIn("NARRATIVE_LED", out)

    def test_cap_keeps_tail(self):
        self.assertEqual(run.cap_lines(["x" * 600], ["TAIL"], cap=50)[-1], "TAIL")


class TestVisibility(unittest.TestCase):
    """가시성 규격 v2 — 어떤 줄도 모바일 폭을 넘지 않는다."""

    def _t(self):
        import io as _io, json as _json, os as _os, re as _re
        return _re.sub(r"<[^>]+>", "", run.render_digest(_json.load(_io.open(SNAP,encoding='utf-8')),'https://x/'))

    def test_no_line_exceeds_mobile_width(self):
        for ln in self._t().split("\n"):
            self.assertLessEqual(run.vis_width(ln), run.LINE_COLS, ln)

    def test_no_decorative_emoji(self):
        """전략채널 브리프는 장식 이모지와 색 점 없이 쓴다 (2026-12-25)."""
        self.assertFalse([c for c in self._t() if ord(c) > 0x1F000 or c in "✅❌⚪ℹ️⚠"])


class TestBrief(unittest.TestCase):
    def _report(self, **kw):
        ms_ = lambda i, axis, s, c, t, **x: dict({"id": i, "axis": axis, "label": "① " + i, "status": s, "current": c, "target": t}, **x)
        r = {"date": "2026-12-28", "regime_name": "균형", "regime_short": "기대와 실적이 나란히 가는 중",
             "summary": {"regime": "BALANCED", "gap": 0.0},
             "last": {"date": "2026-12-21", "regime": "NARRATIVE_LED", "gap": 1.0,
                      "status": {"revenue": "FAIL", "margin": "PASS", "bottleneck": "UNKNOWN"}},
             "milestones": [ms_("revenue", "realization", "PASS", 1.7, .25, hits=3, window=4, need=3),
                            ms_("bottleneck", "realization", "PASS", .685, .1),
                            ms_("margin", "realization", "PASS", .089, .03), ms_("rerating", "price", "FAIL", -.449, .2)],
             "watchlist": {"stocks": [{"ticker": "NVDA", "score": 79.2}], "pending": [{"ticker": "AGLT"}]}}
        r.update(kw)
        return r

    def _short(self, **kw):
        return re.sub(r"<[^>]+>", "", run.render_short(self._report(**kw), "https://x/")).split("\n")

    def _digest(self, **kw):
        return re.sub(r"<[^>]+>", "", run.render_digest(self._report(**kw), "https://x/")).split("\n")

    def test_short_text_states_only_what_the_picture_cannot(self):
        self.assertEqual(self._short(notice="계산을 고친 결과"), [
            "로봇 사이클 균형 국면 · 12/28(월)", "12/21 서사 선행에서 바뀜", "계산을 고친 결과",
            "공급 병목은 재고가 매출보다 빨리 늘면 켜짐. 판매 부진일 수도 있음", "대시보드 · 관측 자료이며 매매 신호 아님"])

    def test_quiet_week_is_short(self):
        same = {"date": "2026-12-21", "regime": "BALANCED", "gap": 0.0, "status": {"revenue": "PASS"}}
        out = self._short(last=same, milestones=self._report()["milestones"][2:])
        self.assertEqual(out, ["로봇 사이클 균형 국면 · 12/28(월)", "대시보드 · 관측 자료이며 매매 신호 아님"])

    def test_steps_values_and_changes(self):
        rows = {r["id"]: r for r in run.steps(self._report())}
        self.assertEqual((rows["revenue"]["value"], rows["revenue"]["goal"], rows["revenue"]["ratio"]), ("3회", "3회", 1.0))
        self.assertEqual((rows["bottleneck"]["value"], rows["rerating"]["value"]), ("+69%p", "−45%p"))
        self.assertEqual([k for k, r in rows.items() if r["changed"]], ["revenue", "bottleneck"])

    def test_unknown_step_is_on_hold(self):
        m = dict(self._report()["milestones"][1], status="UNKNOWN", current=None)
        r = run.steps(self._report(milestones=[m]))[0]
        self.assertEqual((r["value"], r["goal"], r["ratio"], r["passed"]), ("보류", "", None, False))

    def test_digest_without_picture_keeps_the_numbers(self):
        out = self._digest(decoupling={"corr": .212, "decoupled": True, "threshold": .35})
        for line in ("통과한 단계 3/4", "· 매출 가속 3회 (기준 3회) *", "· 공급 병목 +69%p (기준 +10%p) *", "· 이익률 확장 +9%p (기준 +3%p)",
                     "· 가격 재평가 −45%p (기준 +20%p)", "기성 자동화주와 상관 0.21, 독립 조짐", "보류 AGLT (공시·이력 부족)"):
            self.assertIn(line, out)
        for ln in out:
            self.assertLessEqual(run.vis_width(ln), run.LINE_COLS, ln)

    def test_falls_back_to_text_when_picture_fails(self):
        import card
        import contextlib
        orig, r = card.render, self._report()
        card.render = lambda *a: (_ for _ in ()).throw(RuntimeError("한글 글꼴 없음"))
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                run.compose(r, run.ROOT / "none.png", "")
        finally:
            card.render = orig
        self.assertEqual(r["photos"], [])
        self.assertIn("통과한 단계 3/4", r["message"])

    def test_picture_for_every_regime(self):
        import card
        import tempfile
        if not card.korean_font():
            self.skipTest("한글 글꼴 없음")
        long = dict(self._report()["milestones"][2], status="FAIL", current=-25.96)
        for regime, gap in (("BALANCED", 0.0), ("NARRATIVE_LED", 1.0), ("REALIZATION_LED", -1.0)):
            r = self._report(summary={"regime": regime, "gap": gap}, milestones=self._report()["milestones"][:2] + [long])
            with tempfile.TemporaryDirectory() as d:
                run.compose(r, run.Path(d) / "brief.png", "")
                self.assertGreater(os.path.getsize(os.path.join(d, "brief.png")), 20000)
            self.assertTrue(r["photos"])
