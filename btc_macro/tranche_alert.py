# -*- coding: utf-8 -*-
"""BTC 분할매수 알림 — BTC 매크로 레이더 부속 (2026-12-05 영길님 요청 "응 걸어놔").

12/05 분할매수 계획(1차 지금 · 2차 $38~40k · 3차 주봉 종가가 실현가격 회복, 각 1/3)의 2·3차 조건을
10분마다 판정해, BTC 매크로 레이더와 같은 봇(@spytltgld_strategy_bot, HUB_BOT_TOKEN)으로 바로 보낸다.

  2차  Coinbase BTC-USD 5분봉 저가가 $40,000 · $38,000 을 처음 밟을 때 수준별 1회.
       가격이 그 수준 +5% 위로 돌아가면 다시 장전한다(장전 전 봉은 다시 보지 않는다).
  3차  주봉 종가(월 09:00 KST 마감 = Coinbase 일요일 일봉 종가) > 실현가격일 때.
       실현가격 = Coin Metrics 커뮤니티 PriceUSD / CapMVRVCur. 미충족 → 충족으로 바뀐 주에만 1회.

야간(KST 22:00~07:00)에 생긴 알림은 state 의 pending 에 두었다가 07시 이후 첫 실행에서 보낸다
(Brief Conductor 가 07:41 에 이 워크플로우를 한 번 깨운다). 시세 수집이 6시간 넘게 계속 실패하면
하루 1회 점검 알림만 보낸다. 데이터 오류로는 잡을 실패시키지 않는다(10분 cron 실패 메일 방지).

사용: python3 btc_macro/tranche_alert.py [--mode check|status] [--dry-run] [--now 2026-12-05T16:30]
환경: HUB_BOT_TOKEN, TELEGRAM_CHAT_ID (dry-run 이면 불필요). stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(HERE, "data", "tranche_state.json")

LEVELS = (40000, 38000)          # 2차 매수 구간 상단·하단 (USD, 높은 순)
REARM_PCT = 0.05                 # 수준 +5% 위로 돌아가면 다시 장전
GRAN = 300                       # 5분봉
LOOKBACK_H = 24                  # cron 이 몇 시간 밀려도 터치를 놓치지 않게 (Coinbase 1회 최대 300봉)
HEALTH_AFTER_H = 6               # 판정이 이만큼 계속 실패하면 하루 1회 점검 알림
WEEK_GRACE_MIN = 5               # 주봉 마감(월 00:00 UTC) 뒤 이만큼 지나서 판정
REALIZED_FALLBACK_H = 12         # Coin Metrics 실패 시 이 시간까지 재시도, 이후 bitcoin-data.com(7일 지연) 사용
REALIZED_MAX_AGE_D = 4           # 이보다 오래된 실현가격은 쓰지 않는다(지연 원천 제외)
NIGHT_START, NIGHT_END = 22, 7   # 야간 발송 금지 창 (KST) — 보호 규칙 night-quiet
LATE_NOTE_MIN = 30               # 생긴 지 이만큼 지난 알림은 발송 시점 시세를 한 줄 덧붙인다
SENT_KEEP, PENDING_KEEP = 30, 20
WD = "월화수목금토일"
UA = {"User-Agent": "korea-etf-calmar btc-tranche-alert/1.0", "Accept": "application/json"}


# ---------- 표기 ----------
def usd(x: float) -> str:
    return f"${x:,.0f}"


def krw_man(x: float) -> str:
    return f"{x / 10000:,.0f}만원"


def pct(a: float, b: float) -> str:
    return f"{(a / b - 1) * 100:+.1f}%"


def kst_label(ts: int) -> str:
    d = datetime.fromtimestamp(ts, KST)
    return f"{d.month}/{d.day:02d}({WD[d.weekday()]}) {d:%H:%M}"


def krw_line(up: dict) -> str | None:
    """업비트 원화 시세 + 계산 환율(USDT 가격 기준 — 영길님 자금 표기 규칙)."""
    if up.get("krw_btc") and up.get("usdt"):
        return f"업비트 {krw_man(up['krw_btc'])} · USDT {up['usdt']:,.0f}원"
    if up.get("krw_btc"):
        return f"업비트 {krw_man(up['krw_btc'])}"
    return None


def is_night(now: datetime) -> bool:
    h = now.astimezone(KST).hour
    return h >= NIGHT_START or h < NIGHT_END


# ---------- 수집 ----------
def http_json(url: str, tries: int = 3, timeout: int = 15):
    last: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            last = e
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 401, 403, 404):
                break
            if i + 1 < tries:
                time.sleep(2 * (i + 1))
    code = f" {last.code}" if isinstance(last, urllib.error.HTTPError) else ""
    raise RuntimeError(f"{urllib.parse.urlsplit(url).netloc} {type(last).__name__}{code}")


def parse_coinbase(rows) -> list[tuple[int, float, float]]:
    """Coinbase candles [[time, low, high, open, close, volume], ...](최신순) → [(t, low, close)] 오름차순."""
    return sorted((int(r[0]), float(r[1]), float(r[4])) for r in rows if isinstance(r, list) and len(r) >= 5)


def parse_kraken(js: dict) -> list[tuple[int, float, float]]:
    """Kraken OHLC {result: {XXBTZUSD: [[time, o, h, l, c, vwap, vol, n], ...], last}} → [(t, low, close)]."""
    if js.get("error"):
        raise ValueError(f"kraken {js['error'][:1]}")
    res = js["result"]
    key = next(k for k in res if k != "last")
    return sorted((int(r[0]), float(r[3]), float(r[4])) for r in res[key])


def parse_bitstamp(js: dict) -> list[tuple[int, float, float]]:
    """Bitstamp ohlc {data: {ohlc: [{timestamp, low, close, ...}]}} → [(t, low, close)]."""
    return sorted((int(r["timestamp"]), float(r["low"]), float(r["close"])) for r in js["data"]["ohlc"])


def parse_cm_realized(js: dict) -> tuple[float, str] | None:
    """Coin Metrics 일별 PriceUSD / CapMVRVCur = 실현가격. 가장 최근 유효 행 (값, YYYY-MM-DD)."""
    best = None
    for r in sorted(js.get("data", []), key=lambda r: str(r.get("time", ""))):
        try:
            p, m = float(r["PriceUSD"]), float(r["CapMVRVCur"])
        except (KeyError, TypeError, ValueError):
            continue
        if p > 0 and m > 0:
            best = (p / m, str(r["time"])[:10])
    return best


class Feeds:
    """외부 시세 원천. 테스트는 같은 메서드를 가진 가짜로 바꾼다."""

    def candles(self, start: int, end: int, gran: int) -> tuple[list[tuple[int, float, float]], str]:
        iso = lambda t: datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        limit = min(1000, (end - start) // gran + 2)
        tries = [
            ("Coinbase", lambda: parse_coinbase(http_json(
                "https://api.exchange.coinbase.com/products/BTC-USD/candles"
                f"?granularity={gran}&start={iso(start)}&end={iso(end)}"))),
            ("Kraken", lambda: parse_kraken(http_json(
                f"https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval={gran // 60}&since={start - gran}"))),
            ("Bitstamp", lambda: parse_bitstamp(http_json(
                f"https://www.bitstamp.net/api/v2/ohlc/btcusd/?step={gran}&limit={limit}&start={start}"))),
        ]
        errors = []
        for name, fn in tries:
            try:
                rows = [r for r in fn() if start - gran < r[0] <= end]
                if rows:
                    return rows, name
                errors.append(f"{name} 빈 응답")
            except Exception as e:  # noqa: BLE001 — 다음 원천으로
                errors.append(f"{name} {str(e)[:60]}")
        raise RuntimeError(" / ".join(errors))

    def upbit(self) -> dict:
        try:
            rows = http_json("https://api.upbit.com/v1/ticker?markets=KRW-BTC,KRW-USDT", tries=2)
            px = {r["market"]: float(r["trade_price"]) for r in rows}
            return {"krw_btc": px.get("KRW-BTC"), "usdt": px.get("KRW-USDT")}
        except Exception as e:  # noqa: BLE001 — 원화 줄은 없어도 된다
            print(f"[upbit] 실패: {str(e)[:80]}")
            return {}

    def realized(self, now: datetime, allow_delayed: bool) -> dict | None:
        start = (now - timedelta(days=10)).astimezone(UTC).strftime("%Y-%m-%d")
        try:
            got = parse_cm_realized(http_json(
                "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
                f"?assets=btc&metrics=CapMVRVCur,PriceUSD&frequency=1d&start_time={start}&page_size=100"))
            if got:
                return {"price": got[0], "date": got[1], "source": "Coin Metrics", "delayed": False}
        except Exception as e:  # noqa: BLE001
            print(f"[realized] Coin Metrics 실패: {str(e)[:80]}")
        if not allow_delayed:
            return None
        try:
            js = http_json("https://bitcoin-data.com/v1/realized-price/last", tries=2)
            return {"price": float(js["realizedPrice"]), "date": str(js["d"])[:10],
                    "source": "bitcoin-data.com", "delayed": bool(js.get("delayed"))}
        except Exception as e:  # noqa: BLE001
            print(f"[realized] bitcoin-data.com 실패: {str(e)[:80]}")
        return None


# ---------- 판정 ----------
def week_end_for(now: datetime) -> datetime:
    """판정할 수 있는 가장 최근 주봉 마감 시각(월 00:00 UTC = 09:00 KST)."""
    d = now.astimezone(UTC) - timedelta(minutes=WEEK_GRACE_MIN)
    return (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def new_state(now: datetime, candles: list, realized: dict | None) -> dict:
    price, last_low = candles[-1][2], candles[-1][1]
    ts = int(now.timestamp())
    return {
        "version": 1,
        "created_kst": now.astimezone(KST).strftime("%Y-%m-%d %H:%M"),
        "plan": "12/05 분할매수: 1차 지금 · 2차 $38,000~40,000 · 3차 주봉 종가 > 실현가격 (각 1/3)",
        "levels": {str(L): {"armed": price > L and last_low > L, "armed_since": ts, "last_hit": None}
                   for L in LEVELS},
        # 설정 시점에 이미 끝난 주는 판정하지 않는다(실현가격을 깨기 전 주를 '회복'으로 오판하지 않게)
        "weekly": {"last_week_end": week_end_for(now).strftime("%Y-%m-%d"),
                   "met": bool(realized and price > realized["price"])},
        "setup_sent": False,
        "pending": [],
        "sent": [],
        "fail_since": None,
        "health_notified": None,
    }


def check_levels(state: dict, candles: list, now: datetime) -> list[dict]:
    """장전된 수준의 첫 터치를 찾아 끄고, 풀린 수준은 +5% 회복 시 다시 장전한다. 새 터치 목록을 돌려준다."""
    hits = []
    price = candles[-1][2]
    for L in LEVELS:
        s = state["levels"][str(L)]
        if s["armed"]:
            touch = [c for c in candles if c[0] + GRAN > s["armed_since"] and c[1] <= L]
            if touch:
                first = touch[0][0]
                low = min(c[1] for c in candles if c[0] >= first)
                s.update(armed=False, last_hit=first, hit_low=round(low, 2))
                hits.append({"level": L, "t": first, "low": low})
        elif price >= L * (1 + REARM_PCT):
            s.update(armed=True, armed_since=int(now.timestamp()))
            print(f"[level] {usd(L)} 다시 장전 (지금 {usd(price)})")
    return hits


def next_level(state: dict, below: int) -> int | None:
    lower = [L for L in LEVELS if L < below and state["levels"][str(L)]["armed"]]
    return max(lower) if lower else None


# ---------- 메시지 (폰 기준: 한 줄 = 사실 하나, 64자 이하, 장식 이모지 없음) ----------
def msg_t2(hits: list[dict], price: float, src: str, up: dict, nxt: int | None) -> str:
    levels = {h["level"] for h in hits}
    if levels == {LEVELS[0]}:
        title = "2차 구간 진입"
    elif levels == {LEVELS[1]}:
        title = "2차 구간 하단 도달"
    else:
        title = "2차 구간 진입 · 하단까지 도달"
    lines = [f"<b>BTC 분할매수 · {title}</b>"]
    lines += [f"{usd(h['level'])} 터치 · {kst_label(h['t'])} KST" for h in sorted(hits, key=lambda h: -h["level"])]
    lines.append(f"저가 {usd(min(h['low'] for h in hits))} · 지금 {usd(price)} ({src})")
    kl = krw_line(up)
    if kl:
        lines.append(kl)
    lines.append(f"계획: {usd(LEVELS[1])}~{usd(LEVELS[0])}에서 1/3")
    if nxt:
        lines.append(f"다음 알림 {usd(nxt)} 터치")
    return "\n".join(lines)


def msg_t3(week_end: datetime, close: float, rp: dict, up: dict) -> str:
    when = kst_label(int(week_end.timestamp()))
    lines = ["<b>BTC 분할매수 · 3차 조건 충족</b>",
             f"주봉 종가 {usd(close)} · {when} 마감",
             f"실현가격 {usd(rp['price'])} 위 ({pct(close, rp['price'])})",
             f"실현가격: {rp['source']} {rp['date'][5:].replace('-', '/')} 기준"
             + (" (7일 지연 값)" if rp.get("delayed") else "")]
    kl = krw_line(up)
    if kl:
        lines.append(kl)
    lines.append("계획: 주봉 종가로 실현가격 회복 시 1/3")
    return "\n".join(lines)


def _level_status(state: dict, price: float) -> list[str]:
    out = []
    for L in LEVELS:
        s = state["levels"][str(L)]
        if s["armed"]:
            out.append(f"{usd(L)} 대기 ({pct(L, price)})")
        else:
            hit = f" {kst_label(s['last_hit'])}" if s.get("last_hit") else ""
            out.append(f"{usd(L)} 알림 완료{hit}")
    return out


def msg_setup(state: dict, price: float, src: str, up: dict, rp: dict | None) -> str:
    lines = ["<b>BTC 분할매수 알림 설정 완료</b>", f"지금 {usd(price)} ({src})"]
    kl = krw_line(up)
    if kl:
        lines.append(kl)
    lv = "·".join(usd(L) for L in LEVELS)
    ds = "·".join(pct(L, price) for L in LEVELS)
    lines.append(f"2차 알림 {lv} 터치 ({ds})")
    if rp:
        lines.append(f"3차 알림 주봉 종가 > 실현가격 {usd(rp['price'])} ({pct(rp['price'], price)})")
    else:
        lines.append("3차 알림 주봉 종가 > 실현가격")
    already = [L for L in LEVELS if not state["levels"][str(L)]["armed"]]
    if already:
        lines.append(f"이미 구간 안: {'·'.join(usd(L) for L in already)} (+5% 회복 뒤 다시 감시)")
    lines += ["판정 10분마다 · 주봉은 월 09:00 마감 뒤",
              "밤(22~07시)에 생긴 알림은 아침에 발송"]
    return "\n".join(lines)


def msg_status(state: dict, price: float, src: str, up: dict, rp: dict | None) -> str:
    lines = ["<b>BTC 분할매수 알림 · 현재 상태</b>", f"지금 {usd(price)} ({src})"]
    kl = krw_line(up)
    if kl:
        lines.append(kl)
    lines.append("2차 " + " · ".join(_level_status(state, price)))
    if rp:
        lines.append(f"3차 실현가격 {usd(rp['price'])} ({pct(rp['price'], price)})")
    w = state["weekly"]
    if w.get("close") and w.get("realized"):
        mark = "충족" if w.get("met") else "미충족"
        lines.append(f"지난 주봉 {usd(w['close'])} vs {usd(w['realized'])} {mark}")
    return "\n".join(lines)


def msg_health(hours: float) -> str:
    return "\n".join(["<b>BTC 분할매수 알림 · 점검 필요</b>",
                      f"판정이 {hours:.0f}시간째 실패 — 2·3차 알림이 멈춰 있음",
                      "자료: korea-etf-calmar btc-tranche-alert.yml"])


# ---------- 발송 ----------
def tg_send(token: str, chat: str, text: str) -> int:
    """텔레그램 1건 발송 → message_id. 토큰이 든 URL·예외 문자열은 밖으로 내보내지 않는다."""
    token, chat = "".join((token or "").split()), "".join((chat or "").split())
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    def post(payload: dict) -> dict:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(payload).encode(), method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))

    base = {"chat_id": chat, "text": text, "disable_web_page_preview": "true"}
    try:
        try:
            body = post({**base, "parse_mode": "HTML"})
        except urllib.error.HTTPError as e:
            if e.code != 400:
                raise
            body = post({**base, "text": re.sub(r"<[^>]+>", "", text)})     # 태그 오류 시 평문 재시도
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"telegram HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise RuntimeError(f"telegram {type(e).__name__}") from None
    if not body.get("ok"):
        raise RuntimeError(f"telegram 응답 오류 {str(body.get('description', ''))[:60]}")
    return int(body["result"]["message_id"])


# ---------- 실행 ----------
def queue(state: dict, kind: str, eid: str, text: str, now: datetime) -> None:
    if any(p["id"] == eid for p in state["pending"]) or any(s["id"] == eid for s in state["sent"]):
        return
    state["pending"].append({"id": eid, "kind": kind, "at": int(now.timestamp()), "text": text})
    state["pending"] = state["pending"][-PENDING_KEEP:]
    print(f"[queue] {kind} {eid}")


def mark_failure(state: dict, now: datetime, why: str) -> None:
    print(f"[fail] {why}")
    if not state.get("fail_since"):
        state["fail_since"] = int(now.timestamp())
    hours = (now.timestamp() - state["fail_since"]) / 3600
    today = now.astimezone(KST).strftime("%Y-%m-%d")
    if hours >= HEALTH_AFTER_H and state.get("health_notified") != today:
        state["health_notified"] = today
        queue(state, "health", f"health-{today}", msg_health(hours), now)


def evaluate_week(state: dict, feeds, now: datetime) -> None:
    we = week_end_for(now)
    w = state["weekly"]
    key = we.strftime("%Y-%m-%d")
    if w.get("last_week_end") and w["last_week_end"] >= key:
        return
    t_end = int(we.timestamp())
    rows, src = feeds.candles(t_end - 3 * 86400, t_end, 86400)
    sunday = [r for r in rows if r[0] == t_end - 86400]
    if not sunday:
        print(f"[week] {key} 일요일 일봉 아직 없음 — 다음 실행에서")
        return
    close = sunday[0][2]
    late = (now - we) >= timedelta(hours=REALIZED_FALLBACK_H)
    rp = feeds.realized(now, allow_delayed=late)
    if rp and not rp.get("delayed") and rp["date"] < (we - timedelta(days=REALIZED_MAX_AGE_D)).strftime("%Y-%m-%d"):
        rp = None
    if not rp:
        print(f"[week] {key} 실현가격 없음 — 다음 실행에서" + ("" if late else f" ({REALIZED_FALLBACK_H}시간 뒤 지연 원천 허용)"))
        return
    met = close > rp["price"]
    print(f"[week] {key} 주봉 종가 {usd(close)} ({src}) vs 실현가격 {usd(rp['price'])} ({rp['source']} {rp['date']}) → "
          f"{'충족' if met else '미충족'}")
    if met and not w.get("met"):
        queue(state, "t3", f"t3-{key}", msg_t3(we, close, rp, feeds.upbit()), now)
    state["weekly"] = {"last_week_end": key, "met": met, "close": round(close, 2), "realized": round(rp["price"], 2),
                       "realized_date": rp["date"], "realized_source": rp["source"], "candle_source": src}


def deliver(state: dict, now: datetime, send, feeds, price: float | None, src: str | None, dry: bool) -> None:
    if not state["pending"]:
        return
    if is_night(now):
        print(f"[night] {now.astimezone(KST):%H:%M} KST — 야간 발송 금지 창, {len(state['pending'])}건 보류")
        return
    up = None
    for p in list(state["pending"]):
        text = p["text"]
        if price and now.timestamp() - p["at"] >= LATE_NOTE_MIN * 60 and p["kind"] in ("t2", "t3"):
            if up is None:
                up = feeds.upbit()
            note = f"발송 시점 {now.astimezone(KST):%H:%M} · 지금 {usd(price)} ({src})"
            if up.get("krw_btc"):
                note += f" · 업비트 {krw_man(up['krw_btc'])}"
            text = f"{text}\n{note}"
        if dry:
            print(f"\n----- [DRY] {p['kind']} {p['id']} -----\n{text}\n")
            state["pending"].remove(p)
            continue
        try:
            mid = send(text)
        except Exception as e:  # noqa: BLE001 — 다음 실행에서 다시
            print(f"[telegram] 발송 실패 {p['id']}: {str(e)[:80]}")
            return
        print(f"[telegram] ok message_id={mid} ({p['kind']} {p['id']})")
        state["pending"].remove(p)
        state["sent"] = (state["sent"] + [{"id": p["id"], "kind": p["kind"], "message_id": mid,
                                           "sent_kst": now.astimezone(KST).strftime("%Y-%m-%d %H:%M")}])[-SENT_KEEP:]
        if p["kind"] == "setup":
            state["setup_sent"] = True


def run(state: dict | None, now: datetime, mode: str, feeds, send, dry: bool = False) -> dict | None:
    """한 번 판정·발송하고 갱신된 state 를 돌려준다(처음 설정에 실패하면 None)."""
    end = int(now.timestamp())
    since = end - LOOKBACK_H * 3600          # 장전 시각 이전 봉은 check_levels 가 거른다
    try:
        candles, src = feeds.candles(since, end, GRAN)
    except Exception as e:  # noqa: BLE001
        if state is None:
            print(f"[setup] 시세를 못 받아 설정을 미룸: {str(e)[:120]}")
            return None
        mark_failure(state, now, f"5분봉 수집 실패: {str(e)[:120]}")
        deliver(state, now, send, feeds, None, None, dry)
        return state
    price = candles[-1][2]
    print(f"[price] {usd(price)} ({src}, 5분봉 {len(candles)}개)")

    if state is None:
        rp = feeds.realized(now, allow_delayed=True)
        state = new_state(now, candles, rp)
        queue(state, "setup", f"setup-{end}", msg_setup(state, price, src, feeds.upbit(), rp), now)
    else:
        if state.get("fail_since"):
            print("[fail] 복구됨")
        state["fail_since"] = None
        hits = check_levels(state, candles, now)
        if hits:
            nxt = next_level(state, min(h["level"] for h in hits))
            eid = "t2-" + "_".join(f"{h['level']}-{h['t']}" for h in hits)
            queue(state, "t2", eid, msg_t2(hits, price, src, feeds.upbit(), nxt), now)
        try:
            evaluate_week(state, feeds, now)
        except Exception as e:  # noqa: BLE001 — 주봉 판정은 다음 실행에서 다시
            print(f"[week] 판정 보류: {str(e)[:120]}")

    if mode == "status":
        if is_night(now):
            print("[status] 야간이라 상태 메시지 생략")
        else:
            rp = feeds.realized(now, allow_delayed=True)
            queue(state, "status", f"status-{end}", msg_status(state, price, src, feeds.upbit(), rp), now)

    deliver(state, now, send, feeds, price, src, dry)
    return state


def load_state(path: str = STATE_PATH) -> dict | None:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_state(state: dict, path: str = STATE_PATH) -> bool:
    text = json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["check", "status"], default="check")
    ap.add_argument("--dry-run", action="store_true", help="발송·저장 없이 판정과 메시지만 출력")
    ap.add_argument("--now", help="KST 시각 지정(테스트용) 예: 2026-12-05T16:30")
    ap.add_argument("--state", default=STATE_PATH)
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now).replace(tzinfo=KST) if a.now else datetime.now(KST)

    token, chat = os.environ.get("HUB_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not a.dry_run and not (token.strip() and chat.strip()):
        print("::error::HUB_BOT_TOKEN / TELEGRAM_CHAT_ID 가 없습니다")
        return 1
    send = lambda text: tg_send(token, chat, text)  # noqa: E731

    state = load_state(a.state)
    try:
        new = run(state, now, a.mode, Feeds(), send, dry=a.dry_run)
    except Exception as e:  # noqa: BLE001 — 10분 cron 이 실패 메일을 쏟지 않게, 상태에 남기고 점검 알림으로 올린다
        tb = traceback.format_exc().replace(token, "***") if token else traceback.format_exc()
        print(f"::warning::판정 중 예외 {type(e).__name__}\n{tb[-1500:]}")
        if state is None:
            return 0
        new = state
        mark_failure(new, now, f"예외 {type(e).__name__}")
        try:
            deliver(new, now, send, Feeds(), None, None, a.dry_run)
        except Exception as e2:  # noqa: BLE001
            print(f"[telegram] 점검 알림 실패 {type(e2).__name__}")
    if new is None or a.dry_run:
        return 0
    print("[state] 저장" if save_state(new, a.state) else "[state] 변경 없음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
