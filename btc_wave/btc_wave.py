#!/usr/bin/env python3
"""
BTC 엘리어트 파동 판정 — 코스피 엘리어트 파동(kospi_wave)과 같은 규칙을 비트코인 주봉에 적용 (2027-01-02 영길님 요청).

- 규칙·점수·판정은 kospi_wave 모듈을 그대로 쓴다(지그재그 → 5파 카운트 → ABC 추적 → C파 완성도 0~100).
  비트코인 변동성에 맞춰 지그재그 반전폭 15%, 5파 고점 탐색 130주, 0파 저점 탐색 170주로만 바꾼다.
- 데이터: Kraken 공개 OHLC (XBTUSD 주봉 2013-10~ · 일봉). 일봉은 UTC 00:00 = KST 09:00 마감.
- 과거 유사 사례는 주가지수 라이브러리 대신 비트코인 자체의 지난 사이클(2013·2017·2021 고점 이후 경로)을 쓴다.
- 산출: btc_wave/data/latest.json(message + 카드용 필드) · history.json. 발송은 Brief Hub(카드 그림은 brief_hub/viz.py).

  python btc_wave/btc_wave.py            # 새 확정 일봉이 없으면 종료(멱등)
  python btc_wave/btc_wave.py --force    # 다시 계산
  python btc_wave/btc_wave.py --dry      # 파일을 쓰지 않고 본문만 출력
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "kospi_wave"))
import kospi_wave as W  # noqa: E402

K = W.K
W.ZZ_PCT, W.PEAK_WIN, W.BASE_WIN = 0.25, 130, 170          # 비트코인 주봉용 매개변수 (반전폭 15%는 2025-10 급락 꼬리를 A파로 잡아 25% 사용)
W.find_analogs = lambda *a, **k: None                       # 주가지수 유사 사례는 쓰지 않는다


_track_abc, _score_items = W.track_abc, W.score_items


def track_abc(df, imp, pct):
    """B = A 저점과 C 저점 사이의 최고가. 원 규칙은 첫 25% 하락 직전 고점을 B로 두는데, 비트코인은 그 뒤 반등이
    그 고점을 넘는 복합 조정이 잦아 C의 길이와 기간이 부풀려진다."""
    res = _track_abc(df, imp, pct)
    if res.get("stage") == "C":
        i5 = imp["5"]["i"]
        a, c = res["A"]["k"], res["C"]["k"]
        hi = df["High"].to_numpy(float)[i5 + a:i5 + c + 1]
        if len(hi) > 1:
            k = a + int(hi.argmax())
            if hi.max() < imp["5"]["p"] and k != res["B"]["k"]:
                res["B"] = {"p": float(hi.max()), "date": df.index[i5 + k].strftime("%Y-%m-%d"), "k": k}
    return res


def score_items(o):
    """4파 저점 항목: 원 규칙은 4파 저점에 가까울수록 만점인데, 저점을 10% 넘게 하향 이탈하면 만점이 아니라 0점으로 둔다."""
    it = _score_items(o)
    imp = o["impulse"]
    if imp.get("valid"):
        gap = o["price"] / imp["4"]["p"] - 1
        if gap < -0.10:
            for x in it:
                if x["text"].startswith("4파 저점"):
                    x.update({"pts": 0.0, "light": "🔴", "text": f"4파 저점 {K.fmt(imp['4']['p'])} 하향 이탈 ({gap * 100:+.1f}%)"})
    return it


W.track_abc, W.score_items = track_abc, score_items


def _no_envelope(daily):
    raise RuntimeError("BTC는 엔벨로프 미사용")


W.envelope = _no_envelope

KST = timezone(timedelta(hours=9))
OUT_PATH = os.path.join(HERE, "data", "latest.json")
HIST_PATH = os.path.join(HERE, "data", "history.json")
CYCLE_PEAKS = ("2013-11-28", "2017-12-14", "2021-11-11")    # 지난 사이클 고점 부근(±8주 안에서 실제 고점을 찾는다)
PATH_WEEKS = 110


def kraken(interval: int) -> pd.DataFrame:
    last = None
    for i in range(4):
        try:
            req = urllib.request.Request(f"https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval={interval}",
                                         headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                j = json.load(r)
            if j.get("error"):
                raise RuntimeError(str(j["error"]))
            rows = next(v for k, v in j["result"].items() if k != "last")
            df = pd.DataFrame([[float(x) for x in r[1:5]] for r in rows], columns=["Open", "High", "Low", "Close"],
                              index=pd.to_datetime([r[0] for r in rows], unit="s"))
            return df
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"kraken interval {interval}: {last}")


def fetch() -> tuple[pd.DataFrame, pd.DataFrame]:
    weekly, daily = kraken(10080), kraken(1440)
    daily = daily.iloc[:-1]                                  # 마지막 행은 진행 중인 일봉
    if len(weekly) < 260 or len(daily) < 30:
        raise RuntimeError(f"데이터 부족: 주봉 {len(weekly)} · 일봉 {len(daily)}")
    weekly = weekly.copy()
    px = float(daily["Close"].iloc[-1])                      # 진행 중인 주봉을 마지막 확정 일봉으로 맞춘다
    weekly.iloc[-1, weekly.columns.get_loc("Close")] = px
    return weekly, daily


def cycles(df: pd.DataFrame, imp: dict) -> dict:
    """지난 사이클 고점 이후 경로(주봉 종가 기준, 고점=100)와 바닥까지의 주수·낙폭. 초기 데이터의 비정상 꼬리를 피하려고 종가만 쓴다."""
    cl = df["Close"].to_numpy(float)
    out = []
    for d in CYCLE_PEAKS:
        c = int(df.index.searchsorted(pd.Timestamp(d)))
        a, b = max(0, c - 8), min(len(df), c + 9)
        if b - a < 3 or b >= len(df) - 10:
            continue
        ip = a + int(cl[a:b].argmax())
        end = min(len(df), ip + PATH_WEEKS + 1)
        il = ip + int(cl[ip:min(len(df), ip + 80)].argmin())
        out.append({"label": str(df.index[ip].year), "peak_date": df.index[ip].strftime("%Y-%m-%d"), "peak": cl[ip],
                    "path": [round(x / cl[ip] * 100, 1) for x in cl[ip:end]],
                    "weeks_to_low": il - ip, "dd_low": round((cl[il] / cl[ip] - 1) * 100, 1)})
    i5 = imp["5"]["i"]
    ip = max(0, i5 - 2) + int(cl[max(0, i5 - 2):i5 + 3].argmax())            # 5파 고점 주 부근의 종가 고점
    cur = [round(x / cl[ip] * 100, 1) for x in cl[ip:]]
    res = {"past": out, "cur_path": cur, "cur_peak_date": df.index[ip].strftime("%Y-%m-%d"), "weeks_since": len(df) - 1 - ip,
           "dd_now": round((cl[-1] / cl[ip] - 1) * 100, 1), "dd_low_now": round((cl[ip:].min() / cl[ip] - 1) * 100, 1)}
    if out:
        w = sorted(x["weeks_to_low"] for x in out)
        dd = sorted(x["dd_low"] for x in out)
        res.update({"weeks_to_low_range": [w[0], w[-1]], "weeks_to_low_med": w[len(w) // 2],
                    "dd_low_range": [dd[0], dd[-1]], "dd_low_med": dd[len(dd) // 2]})
    return res


def build_message(o: dict, prev: dict | None) -> str:
    msg = W.build_message(o, prev).replace("KOSPI 엘리어트 파동", "BTC 엘리어트 파동").replace("KOSPI", "BTC")
    msg = msg.replace("종가 기준", "UTC 종가 기준", 1)

    def _below(m):                                           # 현재가보다 위에 있는 값은 지지 후보에서 뺀다
        keep = [x for x in m.group(1).split(" · ") if float(x.replace(",", "")) < o["price"]]
        return "· 아래 지지 후보: " + (" · ".join(keep) if keep else "해당 없음")
    import re
    msg = re.sub(r"· 아래 지지 후보: ([\d,]+(?: · [\d,]+)*)", _below, msg)
    cy = o.get("cycles") or {}
    if cy.get("past"):
        L = ["", "〈지난 사이클 비교 · 고점 이후〉",
             f"· 현재 {cy['weeks_since']}주차 · 고점 대비 {cy['dd_now']:+.0f}% (최저 {cy['dd_low_now']:+.0f}%) · 주봉 종가 기준"]
        L += [f"· {c['label']} 고점: {c['weeks_to_low']}주 뒤 바닥 · 낙폭 {c['dd_low']:+.0f}%" for c in cy["past"]]
        msg = msg.rstrip() + "\n" + "\n".join(L) + "\n<i>※ 지난 사이클은 관측 기록이며 이번 사이클의 예측이 아님.</i>"
    return msg


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=float)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.now(KST)
    weekly, daily = fetch()
    close_date = daily.index[-1].strftime("%Y-%m-%d")
    hub_date = (daily.index[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")     # 일봉 마감(KST 09:00)이 속한 날
    prev_latest = load(OUT_PATH)
    if not a.force and not a.dry and prev_latest and prev_latest.get("hub_date") == hub_date and prev_latest.get("message"):
        print(f"[skip] 새 확정 일봉 없음 (hub_date {hub_date})")
        return 0
    o = W.analyze(weekly, daily, prev_latest)
    o["cycles"] = cycles(weekly, o["impulse"])
    hist = load(HIST_PATH) or []
    prev = next((h for h in reversed(hist) if h.get("close_date") != o["close_date"]), None)
    msg = build_message(o, prev)
    if a.dry:
        print(msg)
        return 0
    payload = {"as_of_kst": now.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "hub_date": hub_date, "source": "Kraken XBTUSD (주봉·일봉)",
               "asset": "BTC", **o, "message": msg}
    write(OUT_PATH, payload)
    hist = [h for h in hist if h.get("close_date") != o["close_date"]] + [W.slim(o)]
    write(HIST_PATH, hist[-400:])
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
