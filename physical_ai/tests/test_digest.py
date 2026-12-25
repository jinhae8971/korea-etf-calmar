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
        ms_ = lambda i, s, c, t, **x: dict({"id": i, "label": "① " + i, "status": s, "current": c, "target": t}, **x)
        r = {"date": "2026-12-28", "regime_text": "서사와 실현이 나란히 진행 중", "summary": {"regime": "BALANCED"},
             "last": {"date": "2026-12-21", "regime": "NARRATIVE_LED",
                      "status": {"revenue": "FAIL", "margin": "FAIL", "bottleneck": "UNKNOWN"}},
             "milestones": [ms_("revenue", "PASS", 1.7, .25, hits=3, window=4, need=3), ms_("bottleneck", "PASS", .685, .1),
                            ms_("margin", "FAIL", -63.31, .03), ms_("rerating", "FAIL", -.449, .2)],
             "watchlist": {"stocks": [{"ticker": "NVDA", "score": 79.2}], "pending": [{"ticker": "AGLT"}]}}
        r.update(kw)
        return r

    def _text(self, **kw):
        return re.sub(r"<[^>]+>", "", run.render_digest(self._report(**kw), "https://x/"))

    def test_regime_change_is_stated(self):
        self.assertIn("국면: 균형 (12/21 서사 선행에서 바뀜)", self._text())
        same = self._text(last={"date": "2026-12-21", "regime": "BALANCED", "status": {"revenue": "PASS"}})
        self.assertNotIn("바뀜", same)
        self.assertNotIn("*", same)

    def test_only_changed_milestones_are_marked(self):
        lines = self._text().split("\n")
        self.assertIn("· 매출 가속 4개 분기 중 3회 (기준 3회) *", lines)
        self.assertIn("· 공급 병목 +69%p (기준 +10%p) *", lines)
        self.assertIn("· 이익률 확장 (기준 +3%p)", lines)            # 수백 %p 로 튄 값은 쓰지 않는다
        self.assertIn("· 주가 S&amp;P500 대비 -45%p (기준 +20%p)", lines)

    def test_too_wide_milestone_moves_goal_to_next_line(self):
        rows = run._milestone_rows({"id": "narrative", "label": "① 서사 점화", "status": "PASS",
                                    "current": 111.1, "target": 3.0}, " *")
        self.assertEqual(rows, ["· 서사 점화 공시 언급 111.1배 *", "  기준 3배"])

    def test_first_run_and_extreme_values_fit(self):
        for kw in ({"last": None}, {"notice": "시장 변화가 아니라 빠져 있던 4분기 실적을 계산에 넣은 결과"}):
            for ln in self._text(**kw).split("\n"):
                self.assertLessEqual(run.vis_width(ln), run.LINE_COLS, ln)

    def test_pending_and_decoupling_are_shown(self):
        out = self._text(decoupling={"corr": .212, "decoupled": True, "threshold": .35})
        self.assertIn("보류 AGLT", out)
        self.assertIn("기성 자동화주와 상관 0.21, 독립 조짐", out)
