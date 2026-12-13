"""삼성전자 영업이익 사이클 — 주가·분기 영업이익·영업이익 증가율(YoY)로 주가 고점·저점 구간을 가늠한다.

2026-12-13 영길님 요청(머니코믹스 영상 참고: "주가, 영업이익, 영업이익증가율 기반으로 주가 고점/저점을 예상하는 대시보드, 주 1회 텔레그램").
핵심 가설(과거 사이클로 매번 다시 계산해 표로 검증):
  · 주가 고점은 영업이익 '금액'의 고점이 아니라 '증가율(YoY)'의 고점 부근에서 나온다.
  · 주가 저점은 증가율(YoY) 저점보다 몇 분기 먼저 나온다.
계산은 모두 순수 함수, 수집(run)만 네트워크를 쓴다. 출력: data/latest.json(허브 본문·사진·state), docs/samsung-op-cycle/.
예측이 아니라 과거 관계에 현재 위치를 대입한 참고 자료다(사이클 표본 4~5개).
"""
from __future__ import annotations

import json
import os
import re
import ssl
import statistics
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
DOCS = os.path.join(ROOT, "docs", "samsung-op-cycle")
KST = timezone(timedelta(hours=9))


# ---------- 분기 유틸 ----------
def q_index(q: str) -> int:
    return int(q[:4]) * 4 + int(q[5]) - 1


def q_label(i: int) -> str:
    return f"{i // 4}Q{i % 4 + 1}"


def month_q(ym: str) -> int:
    y, m = int(ym[:4]), int(ym[5:7])
    return y * 4 + (m - 1) // 3


def q_end_month(i: int) -> str:
    return f"{i // 4}-{(i % 4 + 1) * 3:02d}"


# ---------- 계산 ----------
def merge_history(seed: dict, saved: dict, actual: dict) -> dict:
    """시드 + 저장분 + 이번 실적(분기라벨→조원)을 합친 {분기 index: op}."""
    out = {q_index(seed["start"]) + k: float(v) for k, v in enumerate(seed["op"])}
    for src in (saved, actual):
        for q, v in (src or {}).items():
            out[q_index(q)] = float(v)
    return out


def yoy(ops: dict, i: int):
    a, b = ops.get(i), ops.get(i - 4)
    if a is None or b is None or b <= 0:
        return None
    return (a / b - 1) * 100


def ttm(ops: dict, i: int):
    v = [ops.get(i - k) for k in range(4)]
    return None if any(x is None for x in v) else sum(v)


def zigzag(monthly: list, down: float, up: float) -> list:
    """월 종가 [(ym, close)] → 큰 고점·저점 [(kind, ym, close)]. 고점에서 down 이상 하락/저점에서 up 이상 상승해야 확정."""
    piv, d, ext = [], 1, monthly[0]
    for p in monthly[1:]:
        if d == 1:
            if p[1] > ext[1]:
                ext = p
            elif p[1] < ext[1] * (1 - down):
                piv.append(("H", ext[0], ext[1])); d, ext = -1, p
        else:
            if p[1] < ext[1]:
                ext = p
            elif p[1] > ext[1] * (1 + up):
                piv.append(("L", ext[0], ext[1])); d, ext = 1, p
    return piv, ("H" if d == 1 else "L", ext[0], ext[1])


def cycle_table(pivots: list, ops: dict, ops_ps) -> list:
    """주가 고점·저점마다 증가율 전환 분기와의 시차(분기), 당시 P/OP 배수."""
    rows = []
    for kind, ym, px in pivots:
        pq = month_q(ym)
        win = range(pq - 3, pq + 4) if kind == "H" else range(pq - 2, pq + 5)
        cand = [(yoy(ops, i), i) for i in win if yoy(ops, i) is not None]
        if not cand:
            continue
        v, tq = (max if kind == "H" else min)(cand)
        base = ttm(ops, pq - 1)          # 그 달에 알려져 있던 직전 분기까지의 4분기 합
        lvl = None
        if kind == "H":                   # 영업이익 금액 고점(이후 8분기 안의 최대 분기)
            c2 = [(ops[i], i) for i in range(pq - 1, pq + 9) if i in ops]
            lvl = max(c2)[1] - pq if c2 else None
        rows.append({"kind": kind, "ym": ym, "price": px, "pq": q_label(pq), "turn_q": q_label(tq), "turn_yoy": round(v, 1),
                     "lag_q": tq - pq, "op_peak_lag_q": lvl,
                     "ttm": round(base, 2) if base else None, "mult": round(px / ops_ps(base), 2) if base else None})
    return rows


def phase_of(y_prev, y_now, y_next) -> tuple:
    """(코드, 이름, 설명). 증가율의 부호와 방향으로 사이클 위치를 나눈다. 방향은 다음 분기 추정이 있으면 그것까지 본다."""
    ref = y_next if y_next is not None else y_now
    base = y_now if y_next is not None else y_prev
    rising = (ref is not None and base is not None and ref > base)
    pos = (y_now or 0) > 0
    if pos and rising:
        return "ACCEL", "이익 가속", "증가율이 커지는 구간 — 과거엔 주가 상승 국면"
    if pos:
        return "DECEL", "이익 감속", "이익은 늘지만 증가율이 꺾인 구간 — 과거 주가 고점은 이 전환 부근에서 나왔어요"
    if rising:
        return "RECOVER", "역성장 축소", "증가율이 바닥을 지나 올라오는 구간 — 과거 주가 저점은 이보다 먼저 나왔어요"
    return "CONTRACT", "역성장 심화", "이익이 줄고 감소 폭도 커지는 구간 — 과거 주가 저점이 만들어지던 구간"


def scenario_path(ops: dict, last_q: int, rate: float, n: int) -> dict:
    out, cur = dict(ops), ops[last_q]
    for k in range(1, n + 1):
        cur = cur * (1 + rate)
        out[last_q + k] = cur
    return out


def yoy_trough(path: dict, start_q: int, end_q: int):
    """start_q 이후 증가율이 처음 바닥(다음 분기에 더 내려가지 않는 분기)을 찍는 분기."""
    prev = None
    for i in range(start_q, end_q + 1):
        v = yoy(path, i)
        nxt = yoy(path, i + 1) if i + 1 <= end_q else None
        if v is None:
            continue
        if prev is not None and v <= prev and nxt is not None and nxt >= v - 0.5:
            return i, v
        prev = v
    return None, None


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def analyze(ops_act: dict, est: dict, monthly: list, price: float, shares: float, cfg: dict) -> dict:
    """ops_act {분기 index: 조원 실적}, est {분기 index: 조원 추정}, monthly [(ym, close)], shares(주)."""
    ops = dict(ops_act); ops.update(est)
    last_a = max(ops_act)
    last_e = max(ops)
    ops_ps = lambda t: t * 1e12 / shares          # noqa: E731  4분기 합(조원) → 주당 영업이익(원)
    piv, live = zigzag([m for m in monthly if m[0] >= cfg["pivot_from"]], cfg["zigzag_down"], cfg["zigzag_up"])
    table = cycle_table(piv, ops, ops_ps)
    highs = [r for r in table if r["kind"] == "H"]
    lows = [r for r in table if r["kind"] == "L"]
    y_prev, y_now = yoy(ops, last_a - 1), yoy(ops, last_a)
    y_next = yoy(ops, last_a + 1) if last_a + 1 in est else None
    code, name, desc = phase_of(y_prev, y_now, y_next)
    t_now = ttm(ops_act, last_a)
    mult_now = price / ops_ps(t_now)
    low_mults = sorted(r["mult"] for r in lows if r["mult"])
    high_mults = sorted(r["mult"] for r in highs if r["mult"])
    lag_low = med([r["lag_q"] for r in lows])       # 주가 저점 → 증가율 저점까지 분기 수(+면 주가가 먼저)
    lag_high = med([r["lag_q"] for r in highs])
    scen = []
    for nm, rate in cfg["scenarios"]:
        path = scenario_path(ops, last_e, rate, cfg["scenario_quarters"])
        end = last_e + cfg["scenario_quarters"]
        tq, tv = yoy_trough(path, last_a, end)
        f4 = sum(path[last_e + k] for k in range(1, 5))
        row = {"name": nm, "rate": rate, "fwd4": round(f4, 1), "yoy_trough_q": q_label(tq) if tq else None,
               "yoy_trough": round(tv, 1) if tv is not None else None,
               "yoy_path": [[q_label(i), round(yoy(path, i), 1)] for i in range(last_a + 1, last_e + 5) if yoy(path, i) is not None]}
        if tq and lag_low is not None:
            c = tq - int(round(lag_low))
            row["low_window"] = [q_label(c - 1), q_label(c + 1)]
        if low_mults:
            row["low_band"] = [round(low_mults[0] * ops_ps(f4), -2), round(med(low_mults) * ops_ps(f4), -2)]
        scen.append(row)
    band_now = {"low": [round(low_mults[0] * ops_ps(t_now), -2), round(med(low_mults) * ops_ps(t_now), -2)] if low_mults else None,
                "high_med": round(med(high_mults) * ops_ps(t_now), -2) if high_mults else None}
    series = [{"q": q_label(i), "op": round(ops[i], 2), "yoy": (round(yoy(ops, i), 1) if yoy(ops, i) is not None else None),
               "est": i in est} for i in sorted(ops)]
    dd = (price / live[2] - 1) * 100 if live[0] == "H" else None
    return {"last_q": q_label(last_a), "est_q": [q_label(i) for i in sorted(est)], "op_now": round(ops[last_a], 2),
            "yoy_prev": y_prev, "yoy_now": y_now, "yoy_next": y_next, "qoq_now": (ops[last_a] / ops[last_a - 1] - 1) * 100,
            "phase": code, "phase_name": name, "phase_desc": desc, "ttm": round(t_now, 1), "mult_now": round(mult_now, 2),
            "low_mults": low_mults, "high_mults": high_mults, "lag_low_q": lag_low, "lag_high_q": lag_high,
            "pivots": table, "live_pivot": {"kind": live[0], "ym": live[1], "price": live[2]},
            "since_high_pct": (round(dd, 1) if dd is not None else None) if live[0] == "H" else None,
            "last_confirmed": table[-1] if table else None, "scenarios": scen, "band_now": band_now, "series": series,
            "ops_ps_now": round(ops_ps(t_now)),
            "implied_ttm": (round(price / med(low_mults) * shares / 1e12, 1) if low_mults else None),
            "run_rate": round(ops[last_e] * 4, 1)}


# ---------- 본문 ----------
def pct(v, d=0):
    return "—" if v is None else f"{v:+,.{d}f}%"


def won(v):
    return "—" if v is None else f"{v:,.0f}원"


def _m(s: str) -> str:
    return s.replace("-", "−")


def build_message(a: dict, price: float, wk_chg, date_s: str, url: str) -> str:
    """텔레그램 본문 — 국면 → 주가 → 이익 → 가격대 → 저점 시점 순서로 묶어 한눈에 읽히게 한다(2026-12-13 가시성 개선 요청)."""
    lc = a["last_confirmed"]
    lc_px = lc["price"] if lc else None
    imp_ratio = (a["implied_ttm"] / a["run_rate"]) if a.get("implied_ttm") else None
    s_rate = a["scenarios"][-1]["rate"]
    head, _, tail = a["phase_desc"].partition(" — ")
    L = [f"<b>삼성전자 영업이익 사이클</b> · {date_s}", "",
         f"<b>국면: {a['phase_name']}</b>", f"{head}이에요." + (f" {tail}." if tail else ""), "",
         f"<b>주가</b> {price:,.0f}원" + (f" (주간 {_m(f'{wk_chg:+.1f}')}%)" if wk_chg is not None else "")]
    if lc and lc["kind"] == "H":
        L.append(f"· {int(lc['ym'][5:7])}월 고점 {lc['price']:,.0f}원 대비 {_m(f'{(price / lc_px - 1) * 100:+.0f}')}%")
    elif lc:
        L.append(f"· {lc['ym'][:4]}년 {int(lc['ym'][5:7])}월 저점 {lc['price']:,.0f}원 대비 {_m(f'{(price / lc_px - 1) * 100:+.0f}')}%")
    L += ["", f"<b>이익</b> {a['last_q']} {a['op_now']:.1f}조",
          "· 증가율(YoY) " + _m(f"{pct(a['yoy_prev'])} → {pct(a['yoy_now'])}") +
          (_m(f" → {a['est_q'][0][5:]}분기 추정 {pct(a['yoy_next'])}") if a["yoy_next"] is not None else ""),
          "", f"<b>가격대</b> P/OP {a['mult_now']:.1f}배"]
    if a["low_mults"]:
        L.append(f"· 과거 저점 때 {a['low_mults'][0]:.1f}~{a['low_mults'][-1]:.1f}배(중앙 {med(a['low_mults']):.1f}배)")
    b = a["band_now"]
    if b["low"]:
        L.append(f"· 저점 밴드 {b['low'][0]:,.0f}~{b['low'][1]:,.0f}원 (현 이익 기준)")
    if a.get("implied_ttm"):
        L.append(f"· 현 주가가 반영한 이익 연 {a['implied_ttm']:.0f}조 (최근 분기 연환산 {a['run_rate']:.0f}조 대비 {_m(f'{(imp_ratio - 1) * 100:+.0f}')}%)")
    s = a["scenarios"][-1]
    L += ["", f"<b>저점 시점 가늠</b> (이익이 분기 {_m(f'{s_rate * 100:+.0f}')}%씩 {'줄' if s_rate < 0 else '늘' if s_rate > 0 else '유지될'} 때)"]
    t = f"· 증가율 저점 {s['yoy_trough_q'] or '범위 밖'}"
    if s.get("low_window"):
        t += f" → 주가 저점 구간 {s['low_window'][0]}~{s['low_window'][1][4:]}"
    L.append(t)
    if s.get("low_band"):
        L.append(f"· 그때 밴드 {s['low_band'][0]:,.0f}~{s['low_band'][1]:,.0f}원")
    nh, nl = len(a["high_mults"]), len(a["low_mults"])
    L += ["", f"과거 고점 {nh}회·저점 {nl}회 기준 참고 자료예요. <a href=\"{url}\">대시보드</a>"]
    return "\n".join(L)


# ---------- 수집 ----------
def _get(url: str) -> str:
    ca = os.environ.get("SSL_CERT_FILE") or ("/root/.ccr/ca-bundle.crt" if os.path.exists("/root/.ccr/ca-bundle.crt") else None)
    ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
    last = None
    for _ in range(3):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=25, context=ctx).read().decode()
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


def parse_naver_quarter(d: dict) -> tuple:
    """네이버 금융 분기 실적 JSON → (실적 {분기: 조원}, 추정 {분기: 조원}). 단위 억원 → 조원."""
    fi = d["financeInfo"]
    cons = {t["key"]: t.get("isConsensus") == "Y" for t in fi["trTitleList"]}
    row = next(r for r in fi["rowList"] if r["title"] == "영업이익")
    act, est = {}, {}
    for k, c in row["columns"].items():
        v = (c.get("value") or "").replace(",", "")
        if not re.fullmatch(r"-?\d+(\.\d+)?", v):
            continue
        q = f"{k[:4]}Q{(int(k[4:6]) - 1) // 3 + 1}"
        (est if cons.get(k) else act)[q] = round(float(v) / 10000, 2)
    return act, est


def parse_krw(s: str) -> float:
    """'1,049조 4,070억' → 원."""
    s = s.replace(",", "")
    jo = re.search(r"(\d+)조", s); eok = re.search(r"(\d+)억", s)
    return (int(jo.group(1)) if jo else 0) * 1e12 + (int(eok.group(1)) if eok else 0) * 1e8


def fetch(cfg: dict) -> dict:
    y = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{cfg['yahoo']}?range=max&interval=1mo"))["chart"]["result"][0]
    monthly = {}
    for t, c in zip(y["timestamp"], y["indicators"]["quote"][0]["close"]):
        if c:
            monthly[datetime.fromtimestamp(t, KST).strftime("%Y-%m")] = float(c)
    w = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{cfg['yahoo']}?range=1mo&interval=1d"))["chart"]["result"][0]
    daily = [(datetime.fromtimestamp(t, KST).strftime("%Y-%m-%d"), float(c)) for t, c in zip(w["timestamp"], w["indicators"]["quote"][0]["close"]) if c]
    act, est = parse_naver_quarter(json.loads(_get(f"https://m.stock.naver.com/api/stock/{cfg['symbol']}/finance/quarter")))
    integ = json.loads(_get(f"https://m.stock.naver.com/api/stock/{cfg['symbol']}/integration"))
    cap = next(parse_krw(x["value"]) for x in integ["totalInfos"] if x.get("code") == "marketValue")
    return {"monthly": sorted(monthly.items()), "daily": daily, "act": act, "est": est, "cap": cap}


def _load(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return default


def run() -> dict:
    cfg = _load(os.path.join(HERE, "settings.json"), {})
    seed = _load(os.path.join(DATA, "op_seed.json"), {})
    saved = _load(os.path.join(DATA, "history.json"), {})
    raw = fetch(cfg)
    price_date, price = raw["daily"][-1]
    wk = (price / raw["daily"][-6][1] - 1) * 100 if len(raw["daily"]) >= 6 else None
    shares = raw["cap"] / price
    saved.update(raw["act"])
    ops_act = merge_history(seed, saved, {})
    est = {q_index(q): v for q, v in raw["est"].items() if q_index(q) > max(ops_act)}
    monthly = [m for m in raw["monthly"]]
    monthly[-1] = (monthly[-1][0], price)
    a = analyze(ops_act, est, monthly, price, shares, cfg)
    now = datetime.now(KST)
    wd = "월화수목금토일"[now.weekday()]
    msg = build_message(a, price, wk, f"{now.month}/{now.day}({wd})", cfg["pages_url"])
    out = {"as_of_kst": now.strftime("%Y-%m-%d %H:%M"), "date": now.strftime("%Y-%m-%d"), "price": price, "price_date": price_date,
           "week_chg": wk, "shares": round(shares), "state": f"{a['phase']}|{a['last_q']}|{(a['est_q'] or ['-'])[0]}", "alert": False,
           "analysis": a, "pages_url": cfg["pages_url"], "message": msg, "photos": ["docs/samsung-op-cycle/img/chart.png"],
           "photo_caption": f"삼성전자 영업이익 사이클 · {a['phase_name']} · {now.month}/{now.day}",
           "sources": ["Yahoo Finance(주가)", "네이버 금융(분기 실적·컨센서스·시가총액)"]}
    os.makedirs(DATA, exist_ok=True); os.makedirs(os.path.join(DOCS, "img"), exist_ok=True)
    with open(os.path.join(DATA, "history.json"), "w", encoding="utf-8") as f:
        json.dump(dict(sorted(saved.items())), f, ensure_ascii=False, indent=1)
    try:
        import charts
        charts.render(os.path.join(DOCS, "img", "chart.png"), a, monthly, shares, ops_act, est)
    except Exception as e:  # noqa: BLE001
        print("chart skipped:", e); out["photos"] = [] if not os.path.exists(os.path.join(DOCS, "img", "chart.png")) else out["photos"]
    with open(os.path.join(DATA, "latest.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    import page
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as f:
        f.write(page.render(out))
    print(msg)
    return out


if __name__ == "__main__":
    import sys
    sys.path.insert(0, HERE)
    run()
