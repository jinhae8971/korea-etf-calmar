# -*- coding: utf-8 -*-
"""퍼프 에어드랍 감시 — 우리 포인트·시세·레이더 수준을 모아 거래소별 예상 가치를 계산한다.

python3 collect.py [--points PATH] -> out/<date>/data.json + 다이제스트
  포인트: swing-rebalancer/ops-atlas/state/oipoints.json(주간 운영 점검이 기록, 읽기 전용) 최신 날짜. holdings_override.json 이 있으면 그 값이 우선.
  시세: LIT(coins.llama.fi), USDT/KRW(업비트 KRW-USDT, 실패 시 빗썸) — 원화 환산은 테더 가격 기준.
  레이더: korea-etf-calmar/perp_dex_radar/data/latest.json 의 거래소별 수준(NONE/WATCH/ALERT).
가치 = 포인트 × (FDV × 몫 ÷ TGE 시점 총 포인트) [fdv] 또는 포인트 × (풀 토큰 수 × 토큰 가격 ÷ 총 포인트) [pool]. 가정은 venues.json.
"""
import argparse, datetime as dt, json, os, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def prices():
    out, err = {}, {}
    try:
        j = get("https://coins.llama.fi/prices/current/coingecko:lighter")
        out["LIT"] = float(j["coins"]["coingecko:lighter"]["price"])
    except Exception as e:  # noqa: BLE001
        err["LIT"] = str(e)[:120]
    for name, url, pick in (("upbit", "https://api.upbit.com/v1/ticker?markets=KRW-USDT", lambda j: float(j[0]["trade_price"])),
                            ("bithumb", "https://api.bithumb.com/public/ticker/USDT_KRW", lambda j: float(j["data"]["closing_price"]))):
        try:
            out["USDTKRW"], out["USDTKRW_src"] = pick(get(url)), name
            break
        except Exception as e:  # noqa: BLE001
            err[f"USDTKRW_{name}"] = str(e)[:120]
    return out, err


def holdings(path):
    """{key: {points, as_of, manual, rank}} — 최신 날짜의 venues. 수동 입력 항목은 week(입력 기준 주)를 기준일로 쓴다."""
    d = json.load(open(path, encoding="utf-8"))
    day = sorted(d["days"])[-1]
    out = {}
    for k, v in d["days"][day]["venues"].items():
        as_of = v.get("week") if v.get("manual") else (dt.datetime.fromtimestamp(v["at"], KST).strftime("%Y-%m-%d") if v.get("at") else day)
        out[k] = {"points": float(v.get("total") or 0), "as_of": as_of or day, "manual": bool(v.get("manual")), "rank": v.get("rank")}
    return out, day


def value(v, pts, px):
    rows = []
    for s in v["scenarios"]:
        if v["type"] == "pool":
            price = px.get(v["price_key"])
            pp = None if price is None else v["pool_tokens"] * price / s["total_points"]
        else:
            pp = s["fdv_usd"] * s["share"] / v["total_points"]
        rows.append({"name": s["name"], "per_point": pp, "usd": None if pp is None else pp * pts})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--points", default="/home/claude/swing-rebalancer/ops-atlas/state/oipoints.json")
    ap.add_argument("--radar", default="/home/claude/korea-etf-calmar/perp_dex_radar/data/latest.json")
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, "venues.json"), encoding="utf-8"))
    px, err = prices()
    hold, hold_day = holdings(a.points)
    ov_path = os.path.join(HERE, "holdings_override.json")
    if os.path.exists(ov_path):                               # 영길님이 대화에서 알려 준 값 {key: {points, as_of}}
        for k, v in json.load(open(ov_path, encoding="utf-8")).items():
            if k in hold and str(v.get("as_of", "")) >= str(hold[k]["as_of"]):
                hold[k].update({"points": float(v["points"]), "as_of": v["as_of"], "manual": True})
    try:
        levels = json.load(open(a.radar, encoding="utf-8")).get("levels", {})
    except Exception:  # noqa: BLE001
        levels = {}
    today = dt.datetime.now(KST).date()
    out = {"date": str(today), "prices": px, "errors": err, "holdings_day": hold_day, "venues": {}}
    tot = {"low": 0.0, "ref": 0.0, "high": 0.0}
    for k in cfg["order"]:
        v = cfg["venues"][k]
        h = hold.get(v["holding_key"]) or {"points": 0.0, "as_of": None, "manual": True, "rank": None}
        rows = value(v, h["points"], px)
        usd = [r["usd"] for r in rows if r["usd"] is not None]
        ref = next((r for r in rows if r["name"] == v["ref"]), None)
        age = (today - dt.date.fromisoformat(h["as_of"])).days if h.get("as_of") else None
        dday = (dt.date.fromisoformat(v["tge_date"]) - today).days if v.get("tge_date") else None
        out["venues"][k] = {"points": h["points"], "points_as_of": h["as_of"], "points_age_days": age, "points_manual": h["manual"], "rank": h.get("rank"),
                            "scenarios": rows, "ref": v["ref"], "ref_usd": ref and ref["usd"], "ref_per_point": ref and ref["per_point"],
                            "low_usd": min(usd) if usd else None, "high_usd": max(usd) if usd else None,
                            "dday": dday, "radar_level": levels.get({"lighter": "lighter-rh"}.get(k, k))}
        if usd:
            tot["low"] += min(usd); tot["high"] += max(usd); tot["ref"] += (ref["usd"] if ref and ref["usd"] is not None else 0)
    out["total"] = tot
    odir = os.path.join(HERE, "out", out["date"])
    os.makedirs(odir, exist_ok=True)
    json.dump(out, open(os.path.join(odir, "data.json"), "w"), ensure_ascii=False, indent=1)
    print(f"date={out['date']} prices={px} errors={err} holdings_day={hold_day}")
    for k, x in out["venues"].items():
        v = cfg["venues"][k]
        print(f"{v['name']:<12} {v['status_text']:<14} D{x['dday'] if x['dday'] is not None else '-':>4} pts {x['points']:>10,.1f} ({x['points_as_of']}, {x['points_age_days']}일 전{' 수동' if x['points_manual'] else ''}) "
              + " · ".join(f"{r['name']} ${r['per_point']:.3g}/pt=${r['usd']:,.0f}" for r in x["scenarios"] if r["usd"] is not None) + f" · 기준 {x['ref']} · 레이더 {x['radar_level']}")
    print(f"TOTAL low ${tot['low']:,.0f} ref ${tot['ref']:,.0f} high ${tot['high']:,.0f}" + (f" · ₩{tot['ref'] * px['USDTKRW']:,.0f} (USDT {px['USDTKRW']:,.0f})" if px.get("USDTKRW") else ""))


if __name__ == "__main__":
    main()
