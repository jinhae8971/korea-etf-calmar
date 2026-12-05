# -*- coding: utf-8 -*-
"""BTC 분할매수 알림 — 네트워크 없이 판정·야간 보류·주봉·점검 알림·메시지 형식을 검증한다."""
import io
import json
import os
import re
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tranche_alert as m  # noqa: E402

KST = m.KST
T0 = datetime(2026, 12, 5, 16, 30, tzinfo=KST)          # 설정 시각(토)
RP = {"price": 52059.0, "date": "2026-12-04", "source": "Coin Metrics", "delayed": False}


def flat(end: datetime, price: float, hours: int = 24) -> list:
    """end 까지 5분봉 [(t, low, close)] — 저가는 종가 -0.2%."""
    e = int(end.timestamp()) // 300 * 300
    n = hours * 12
    return [(e - (n - 1 - i) * 300, price * 0.998, price) for i in range(n)]


def dip(rows: list, at: datetime, low: float, close: float | None = None, n: int = 1) -> list:
    """at 이후 n개 봉의 저가를 low 로(종가는 close 또는 그대로)."""
    t = int(at.timestamp()) // 300 * 300
    out, k = [], 0
    for r in rows:
        if r[0] >= t and k < n:
            out.append((r[0], low, close if close is not None else r[2]))
            k += 1
        else:
            out.append(r)
    return out


class FakeFeeds:
    def __init__(self, candles=None, daily=None, realized=RP, upbit=None, fail=False):
        self.c, self.daily, self.rp, self.fail = candles or [], daily or [], realized, fail
        self.up = upbit if upbit is not None else {"krw_btc": 61967000.0, "usdt": 1379.0}

    def candles(self, start, end, gran):
        if self.fail:
            raise RuntimeError("api.exchange.coinbase.com HTTPError 502")
        rows = [r for r in (self.daily if gran == 86400 else self.c) if start - gran < r[0] <= end]
        if not rows:
            raise RuntimeError("빈 응답")
        return rows, "Coinbase"

    def upbit(self):
        return dict(self.up)

    def realized(self, now, allow_delayed):
        return dict(self.rp) if self.rp else None


class Sender:
    def __init__(self):
        self.texts = []

    def __call__(self, text):
        self.texts.append(text)
        return 1000 + len(self.texts)


def setup_state(price=44817.0):
    s = Sender()
    st = m.run(None, T0, "check", FakeFeeds(flat(T0, price)), s)
    return st, s


class ParserTests(unittest.TestCase):
    def test_coinbase_newest_first_to_ascending(self):
        rows = [[1796454600, 44700.0, 44900.0, 44800.0, 44817.35, 12.0],
                [1796454300, 44600.0, 44850.0, 44700.0, 44800.0, 10.0]]
        self.assertEqual(m.parse_coinbase(rows), [(1796454300, 44600.0, 44800.0), (1796454600, 44700.0, 44817.35)])

    def test_kraken(self):
        js = {"error": [], "result": {"XXBTZUSD": [[1796454300, "44700", "44850", "44600.5", "44800.1", "0", "1", 3]],
                                      "last": 1796454300}}
        self.assertEqual(m.parse_kraken(js), [(1796454300, 44600.5, 44800.1)])
        with self.assertRaises(ValueError):
            m.parse_kraken({"error": ["EGeneral:Too many requests"], "result": {}})

    def test_bitstamp(self):
        js = {"data": {"ohlc": [{"timestamp": "1796454600", "low": "44700", "close": "44817"},
                                {"timestamp": "1796454300", "low": "44600", "close": "44800"}]}}
        self.assertEqual(m.parse_bitstamp(js)[0], (1796454300, 44600.0, 44800.0))

    def test_coinmetrics_realized_is_price_over_mvrv(self):
        js = {"data": [{"time": "2026-12-04T00:00:00.000000000Z", "CapMVRVCur": "0.867637469412060793",
                        "PriceUSD": "45168.2680973817"},
                       {"time": "2026-12-03T00:00:00.000000000Z", "CapMVRVCur": "1.0106", "PriceUSD": "52984.7"},
                       {"time": "2026-12-05T00:00:00.000000000Z", "PriceUSD": "44900"}]}       # MVRV 없는 행은 건너뜀
        rp, d = m.parse_cm_realized(js)
        self.assertEqual(d, "2026-12-04")
        self.assertAlmostEqual(rp, 52059.2, delta=1)


class SetupTests(unittest.TestCase):
    def test_first_run_sends_setup_and_marks_current_week_seen(self):
        st, s = setup_state()
        self.assertEqual(len(s.texts), 1)
        self.assertIn("설정 완료", s.texts[0])
        self.assertIn("$40,000·$38,000", s.texts[0])
        self.assertIn("실현가격 $52,059", s.texts[0])
        self.assertTrue(st["setup_sent"])
        self.assertTrue(all(v["armed"] for v in st["levels"].values()))
        self.assertEqual(st["weekly"]["last_week_end"], "2026-11-30")   # 이미 끝난 주(종가 6만 달러대)는 판정 안 함
        self.assertFalse(st["weekly"]["met"])

    def test_no_data_defers_setup(self):
        s = Sender()
        self.assertIsNone(m.run(None, T0, "check", FakeFeeds(fail=True), s))
        self.assertEqual(s.texts, [])

    def test_level_already_below_is_not_armed(self):
        st, s = setup_state(price=39500.0)
        self.assertFalse(st["levels"]["40000"]["armed"])
        self.assertTrue(st["levels"]["38000"]["armed"])
        self.assertIn("이미 구간 안: $40,000", s.texts[0])


class LevelTests(unittest.TestCase):
    def test_touch_40k_alerts_once_and_points_to_38k(self):
        st, _ = setup_state()
        t1 = T0 + timedelta(hours=3)                           # 19:30 (주간 창)
        rows = dip(flat(t1, 41000.0), T0 + timedelta(hours=2), 39880.0, 40100.0)
        s = Sender()
        st = m.run(st, t1, "check", FakeFeeds(rows), s)
        self.assertEqual(len(s.texts), 1)
        self.assertIn("2차 구간 진입", s.texts[0])
        self.assertIn("$40,000 터치 · 12/05(토) 18:30 KST", s.texts[0])
        self.assertIn("다음 알림 $38,000 터치", s.texts[0])
        self.assertIn("업비트 6,197만원 · USDT 1,379원", s.texts[0])
        self.assertFalse(st["levels"]["40000"]["armed"])
        self.assertTrue(st["levels"]["38000"]["armed"])
        s2 = Sender()
        m.run(st, t1 + timedelta(minutes=10), "check", FakeFeeds(rows), s2)
        self.assertEqual(s2.texts, [])                         # 같은 터치로 다시 보내지 않음

    def test_touch_before_setup_is_ignored(self):
        st, _ = setup_state()
        t1 = T0 + timedelta(hours=1)
        rows = dip(flat(t1, 44000.0), T0 - timedelta(hours=3), 39000.0)   # 설정 3시간 전 터치
        s = Sender()
        m.run(st, t1, "check", FakeFeeds(rows), s)
        self.assertEqual(s.texts, [])

    def test_gap_through_both_levels_is_one_message(self):
        st, _ = setup_state()
        t1 = T0 + timedelta(hours=2)
        rows = dip(flat(t1, 41000.0), T0 + timedelta(hours=1), 37500.0, 37900.0)
        s = Sender()
        st = m.run(st, t1, "check", FakeFeeds(rows), s)
        self.assertEqual(len(s.texts), 1)
        self.assertIn("하단까지 도달", s.texts[0])
        self.assertNotIn("다음 알림", s.texts[0])
        self.assertFalse(any(v["armed"] for v in st["levels"].values()))

    def test_rearm_after_5pct_then_new_touch_only(self):
        st, _ = setup_state()
        t1 = T0 + timedelta(hours=1)                           # 17:30
        rows = dip(flat(t1, 41000.0), T0 + timedelta(minutes=30), 39900.0)
        st = m.run(st, t1, "check", FakeFeeds(rows), Sender())
        t2 = t1 + timedelta(hours=1)                           # 18:30 — 42,100 회복 → 다시 장전 (옛 터치 봉은 24시간 창에 남아 있음)
        rows2 = dip(flat(t2, 42100.0), T0 + timedelta(minutes=30), 39900.0)
        s = Sender()
        st = m.run(st, t2, "check", FakeFeeds(rows2), s)
        self.assertTrue(st["levels"]["40000"]["armed"])
        self.assertEqual(s.texts, [])
        s_again = Sender()
        st = m.run(st, t2 + timedelta(minutes=10), "check", FakeFeeds(rows2), s_again)
        self.assertEqual(s_again.texts, [])                     # 장전 전 터치 봉은 다시 세지 않음
        t3 = t2 + timedelta(hours=1)                           # 19:30 — 새 터치
        rows3 = dip(flat(t3, 41000.0), t2 + timedelta(minutes=30), 39950.0)
        s3 = Sender()
        m.run(st, t3, "check", FakeFeeds(rows3), s3)
        self.assertEqual(len(s3.texts), 1)
        self.assertIn("19:00 KST", s3.texts[0])


class NightTests(unittest.TestCase):
    def test_night_touch_waits_for_morning_with_send_time_price(self):
        st, _ = setup_state()
        night = datetime(2026, 12, 6, 2, 10, tzinfo=KST)
        rows = dip(flat(night, 40300.0), datetime(2026, 12, 6, 1, 50, tzinfo=KST), 39700.0)
        s = Sender()
        st = m.run(st, night, "check", FakeFeeds(rows), s)
        self.assertEqual(s.texts, [])
        self.assertEqual([p["kind"] for p in st["pending"]], ["t2"])
        morning = datetime(2026, 12, 6, 7, 41, tzinfo=KST)
        s2 = Sender()
        st = m.run(st, morning, "check", FakeFeeds(flat(morning, 40500.0)), s2)
        self.assertEqual(len(s2.texts), 1)
        self.assertIn("12/06(일) 01:50 KST", s2.texts[0])
        self.assertIn("발송 시점 07:41 · 지금 $40,500", s2.texts[0])
        self.assertEqual(st["pending"], [])
        s3 = Sender()
        m.run(st, morning + timedelta(minutes=10), "check", FakeFeeds(flat(morning, 40500.0)), s3)
        self.assertEqual(s3.texts, [])

    def test_night_window_edges(self):
        self.assertTrue(m.is_night(datetime(2026, 12, 5, 22, 0, tzinfo=KST)))
        self.assertTrue(m.is_night(datetime(2026, 12, 6, 6, 59, tzinfo=KST)))
        self.assertFalse(m.is_night(datetime(2026, 12, 6, 7, 0, tzinfo=KST)))
        self.assertFalse(m.is_night(datetime(2026, 12, 5, 21, 59, tzinfo=KST)))


class WeeklyTests(unittest.TestCase):
    @staticmethod
    def daily(closes: dict) -> list:
        return [(int(datetime.fromisoformat(d + "T00:00:00+00:00").timestamp()), c * 0.97, c) for d, c in closes.items()]

    def test_week_end_boundaries(self):
        self.assertEqual(m.week_end_for(datetime(2026, 12, 7, 9, 3, tzinfo=KST)).strftime("%Y-%m-%d"), "2026-11-30")
        self.assertEqual(m.week_end_for(datetime(2026, 12, 7, 9, 6, tzinfo=KST)).strftime("%Y-%m-%d"), "2026-12-07")
        self.assertEqual(m.week_end_for(T0).strftime("%Y-%m-%d"), "2026-11-30")

    def test_met_only_on_transition(self):
        st, _ = setup_state()
        mon = datetime(2026, 12, 7, 9, 10, tzinfo=KST)
        feeds = FakeFeeds(flat(mon, 53000.0), self.daily({"2026-12-05": 52000, "2026-12-06": 53500, "2026-12-07": 53000}))
        s = Sender()
        st = m.run(st, mon, "check", feeds, s)
        self.assertEqual(len(s.texts), 1)
        self.assertIn("3차 조건 충족", s.texts[0])
        self.assertIn("주봉 종가 $53,500 · 12/07(월) 09:00 마감", s.texts[0])
        self.assertIn("실현가격 $52,059 위 (+2.8%)", s.texts[0])
        self.assertEqual(st["weekly"]["last_week_end"], "2026-12-07")
        s2 = Sender()
        st = m.run(st, mon + timedelta(minutes=10), "check", feeds, s2)
        self.assertEqual(s2.texts, [])
        rp_next = dict(RP, price=52000.0, date="2026-12-12")
        nxt = mon + timedelta(days=7)                          # 다음 주도 위 → 다시 안 보냄
        feeds2 = FakeFeeds(flat(nxt, 54000.0), self.daily({"2026-12-13": 53800, "2026-12-14": 54000}), realized=rp_next)
        s3 = Sender()
        st = m.run(st, nxt, "check", feeds2, s3)
        self.assertEqual(s3.texts, [])
        self.assertEqual(st["weekly"]["last_week_end"], "2026-12-14")
        self.assertTrue(st["weekly"]["met"])
        wk3 = nxt + timedelta(days=7)                          # 아래로 → 재장전
        st = m.run(st, wk3, "check", FakeFeeds(flat(wk3, 50000.0), self.daily({"2026-12-20": 50000}),
                                                realized=dict(rp_next, date="2026-12-19")), Sender())
        self.assertFalse(st["weekly"]["met"])
        wk4 = wk3 + timedelta(days=7)                          # 다시 위 → 다시 알림
        s4 = Sender()
        m.run(st, wk4, "check", FakeFeeds(flat(wk4, 52600.0), self.daily({"2026-12-27": 52600}),
                                          realized=dict(rp_next, date="2026-12-26")), s4)
        self.assertEqual(len(s4.texts), 1)
        self.assertIn("3차 조건 충족", s4.texts[0])

    def test_below_realized_stays_quiet(self):
        st, _ = setup_state()
        mon = datetime(2026, 12, 7, 9, 10, tzinfo=KST)
        s = Sender()
        st = m.run(st, mon, "check", FakeFeeds(flat(mon, 46000.0), self.daily({"2026-12-06": 46100})), s)
        self.assertEqual(s.texts, [])
        self.assertEqual(st["weekly"]["last_week_end"], "2026-12-07")
        self.assertFalse(st["weekly"]["met"])
        self.assertEqual(st["weekly"]["close"], 46100)

    def test_missing_realized_defers_week(self):
        st, _ = setup_state()
        mon = datetime(2026, 12, 7, 10, 0, tzinfo=KST)
        st = m.run(st, mon, "check", FakeFeeds(flat(mon, 53000.0), self.daily({"2026-12-06": 53500}), realized=None),
                   Sender())
        self.assertEqual(st["weekly"]["last_week_end"], "2026-11-30")   # 다음 실행에서 다시

    def test_not_before_weekly_close(self):
        st, _ = setup_state()
        sun = datetime(2026, 12, 7, 8, 59, tzinfo=KST)
        st = m.run(st, sun, "check", FakeFeeds(flat(sun, 53000.0), self.daily({"2026-12-06": 53500})), Sender())
        self.assertEqual(st["weekly"]["last_week_end"], "2026-11-30")


class HealthTests(unittest.TestCase):
    def test_health_after_6h_once_per_day_then_recovers(self):
        st, _ = setup_state()
        bad = FakeFeeds(fail=True)
        t = datetime(2026, 12, 6, 9, 0, tzinfo=KST)
        sent = []
        for h in (0, 5, 6, 7, 11):
            s = Sender()
            st = m.run(st, t + timedelta(hours=h), "check", bad, s)
            sent.append(len(s.texts))
        self.assertEqual(sent, [0, 0, 1, 0, 0])
        s = Sender()
        st = m.run(st, t + timedelta(days=1), "check", bad, s)          # 다음 날 같은 상태면 하루 1회
        self.assertEqual(len(s.texts), 1)
        self.assertIn("점검 필요", s.texts[0])
        now = t + timedelta(days=1, hours=1)
        st = m.run(st, now, "check", FakeFeeds(flat(now, 44000.0)), Sender())
        self.assertIsNone(st["fail_since"])


class StatusTests(unittest.TestCase):
    def test_status_day_and_night(self):
        st, _ = setup_state()
        day = T0 + timedelta(hours=1)
        s = Sender()
        st = m.run(st, day, "status", FakeFeeds(flat(day, 44500.0)), s)
        self.assertEqual(len(s.texts), 1)
        self.assertIn("현재 상태", s.texts[0])
        self.assertIn("$40,000 대기", s.texts[0])
        night = datetime(2026, 12, 5, 23, 0, tzinfo=KST)
        s2 = Sender()
        st = m.run(st, night, "status", FakeFeeds(flat(night, 44500.0)), s2)
        self.assertEqual(s2.texts, [])
        self.assertEqual(st["pending"], [])                  # 야간 상태 요청은 쌓아 두지 않음


class FormatTests(unittest.TestCase):
    EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")

    def messages(self):
        st, s = setup_state()
        we = datetime(2026, 12, 7, 0, 0, tzinfo=m.UTC)
        up = {"krw_btc": 61967000.0, "usdt": 1379.0}
        return s.texts + [
            m.msg_t2([{"level": 40000, "t": 1796500000, "low": 39812.0}, {"level": 38000, "t": 1796500300, "low": 37905.0}],
                     38210.0, "Coinbase", up, None),
            m.msg_t2([{"level": 40000, "t": 1796500000, "low": 39812.0}], 40350.0, "Bitstamp", up, 38000),
            m.msg_t3(we, 54120.0, dict(RP, delayed=True, source="bitcoin-data.com"), up),
            m.msg_status(st, 44817.0, "Coinbase", up, RP),
            m.msg_health(6.2),
        ]

    def test_phone_readable(self):
        for msg in self.messages():
            for line in msg.split("\n"):
                plain = re.sub(r"<[^>]+>", "", line)
                self.assertLessEqual(len(plain), 64, plain)
            self.assertIsNone(self.EMOJI.search(msg), msg)


class SendTests(unittest.TestCase):
    TOKEN = "123456:SECRET-token-value"

    def setUp(self):
        self.orig = urllib.request.urlopen

    def tearDown(self):
        urllib.request.urlopen = self.orig

    def test_ok_returns_message_id(self):
        urllib.request.urlopen = lambda req, timeout=0: io.BytesIO(json.dumps(
            {"ok": True, "result": {"message_id": 4321}}).encode())
        self.assertEqual(m.tg_send(f" {self.TOKEN}\n", "954 ", "<b>x</b>"), 4321)

    def test_errors_never_carry_token(self):
        def boom(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, None)
        urllib.request.urlopen = boom
        with self.assertRaises(RuntimeError) as cm:
            m.tg_send(self.TOKEN, "954", "x")
        self.assertNotIn("SECRET", str(cm.exception))
        self.assertIsNone(cm.exception.__cause__)


class StateFileTests(unittest.TestCase):
    def test_save_is_idempotent(self):
        st, _ = setup_state()
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "data", "tranche_state.json")
            self.assertTrue(m.save_state(st, p))
            self.assertFalse(m.save_state(st, p))
            self.assertEqual(m.load_state(p), json.loads(json.dumps(st)))


if __name__ == "__main__":
    unittest.main(verbosity=1)
