# -*- coding: utf-8 -*-
"""AI security beneficiaries weekly brief: collect prices and decision metrics.

python3 collect.py -> out/<week>/data.json + digest on stdout.  <week> = last NY session date.
1w = 5 sessions, 4w = 20 sessions, 1y = 252 sessions (close to close).
"""
import datetime as dt, http.cookiejar, json, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


def yahoo_daily(sym):
    last = None
    for i in range(5):
        try:
            host = ["query1", "query2"][i % 2]
            req = urllib.request.Request(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=2y&events=div,splits",
                headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=25) as r:
                res = json.load(r)["chart"]["result"][0]
            off = res["meta"].get("gmtoffset", 0)
            idx = [dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date() for t in res["timestamp"]]
            q = res["indicators"]["quote"][0]
            df = pd.DataFrame({"c": q["close"], "v": q["volume"]}, index=pd.DatetimeIndex(idx)).dropna(subset=["c"])
            return df[~df.index.duplicated(keep="last")].sort_index()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"yahoo {sym}: {last}")


def valuations(syms):
    """Consensus-based valuation per stock (Yahoo quoteSummary). Returns ({sym: {...}}, {sym: error}).
    pe = price / next-fiscal-year consensus EPS, g = 2-year EPS CAGR (last reported FY -> next FY), peg = pe / g."""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [("User-Agent", UA)]
    try:
        op.open("https://fc.yahoo.com", timeout=15)
    except Exception:  # noqa: BLE001  (404 is expected; it only sets the cookie)
        pass
    out, err = {}, {}
    crumb, last = None, None
    for i in range(6):
        try:
            crumb = op.open(f"https://query{2 - i % 2}.finance.yahoo.com/v1/test/getcrumb", timeout=15).read().decode()
            break
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (i + 1))
    if not crumb:
        return out, {"_crumb": str(last)[:100]}
    raw = lambda d, k: (d.get(k) or {}).get("raw")  # noqa: E731
    for s in syms:
        for i in range(3):
            try:
                u = (f"https://query{1 + i % 2}.finance.yahoo.com/v10/finance/quoteSummary/{s}"
                     f"?modules=defaultKeyStatistics,financialData,earningsTrend&crumb={urllib.parse.quote(crumb)}")
                r = json.load(op.open(u, timeout=20))["quoteSummary"]["result"][0]
                ks, fd = r["defaultKeyStatistics"], r["financialData"]
                tr = {t["period"]: t for t in r["earningsTrend"]["trend"]}
                y0, y1 = tr["0y"]["earningsEstimate"], tr["+1y"]["earningsEstimate"]
                price, e1, e0, base = raw(fd, "currentPrice"), raw(y1, "avg"), raw(y0, "avg"), raw(y0, "yearAgoEps")
                pe = round(price / e1, 1) if price and e1 and e1 > 0 else None
                g, gb, flag = None, None, None
                if e1 and e1 > 0 and e0 and e0 > 0 and e1 < e0 * 0.7:
                    flag = "추정치 불일치"                      # FY1 far below FY0: split or mixed-basis data, do not map
                elif e1 and e1 > 0 and base and base > 0:
                    g, gb = round(((e1 / base) ** 0.5 - 1) * 100, 1), "2y"
                elif e1 and e1 > 0 and e0 and e0 > 0:
                    g, gb = round((e1 / e0 - 1) * 100, 1), "1y"   # base year was a loss: use FY0 -> FY1
                elif not (e1 and e1 > 0):
                    flag = "적자 추정"
                if g is not None and g <= 0:
                    flag = "이익 감소 추정"
                tgt = raw(fd, "targetMeanPrice")
                out[s] = {"pe": None if flag == "추정치 불일치" else pe, "g": g, "g_basis": gb, "flag": flag,
                          "peg": round(pe / g, 2) if pe and g and g > 0 and not flag else None,
                          "eps_base": base, "eps_fy0": e0, "eps_fy1": e1, "fy1_end": tr["+1y"].get("endDate"),
                          "analysts": raw(y1, "numberOfAnalysts"),
                          "ev_sales": raw(ks, "enterpriseToRevenue"),
                          "rev_g": None if raw(tr["+1y"]["revenueEstimate"], "growth") is None else round(raw(tr["+1y"]["revenueEstimate"], "growth") * 100, 1),
                          "target_gap": round((tgt / price - 1) * 100, 1) if tgt and price else None}
                break
            except Exception as e:  # noqa: BLE001
                err[s] = str(e)[:100]
                time.sleep(2 * (i + 1))
        else:
            continue
        err.pop(s, None)
    return out, err


def rsi(s, n=14):
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return float(100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1])) if dn.iloc[-1] else 100.0


def ret(s, n):
    return None if len(s) <= n else round(float(s.iloc[-1] / s.iloc[-1 - n] - 1) * 100, 1)


def metrics(df):
    s = df["c"]
    hi = float(s.iloc[-252:].max())
    ma = lambda n: float(s.iloc[-n:].mean()) if len(s) >= n else None  # noqa: E731
    m50, m200 = ma(50), ma(200)
    v20 = float(df["v"].iloc[-25:-5].mean()) if len(df) >= 25 else None
    return {"close": round(float(s.iloc[-1]), 2), "w1": ret(s, 5), "w4": ret(s, 20), "w13": ret(s, 63), "y1": ret(s, 252),
            "from_high": round((float(s.iloc[-1]) / hi - 1) * 100, 1),
            "vs50": None if not m50 else round((float(s.iloc[-1]) / m50 - 1) * 100, 1),
            "vs200": None if not m200 else round((float(s.iloc[-1]) / m200 - 1) * 100, 1),
            "rsi": round(rsi(s), 0),
            "vol_ratio": None if not v20 else round(float(df["v"].iloc[-5:].mean()) / v20, 2),
            "last": str(s.index[-1].date()), "first_of_week": str(s.index[-5].date())}


SER = {}


def rel_strength(stocks, out, base="SMH"):
    """Cyber vs SMH: ratio series (rebased to 100 a year ago) for CIBR and the equal-weight basket, and per-stock excess returns."""
    if base not in SER:
        return None
    b = SER[base].iloc[-253:]
    res = {"base": base, "series": {}, "excess": {}}
    eq = pd.concat([SER[t].pct_change() for t in stocks if t in SER], axis=1).mean(axis=1).reindex(b.index).fillna(0)
    lines = {"CIBR": SER.get("CIBR"), "바스켓(동일가중)": (1 + eq).cumprod()}
    for name, ser in lines.items():
        if ser is None:
            continue
        r = (ser.reindex(b.index).ffill() / b).dropna()
        r = r / r.iloc[0] * 100
        ma = r.rolling(50).mean()
        res["series"][name] = {"d": [str(x.date()) for x in r.index], "v": [round(float(x), 2) for x in r],
                               "ma50": [None if pd.isna(x) else round(float(x), 2) for x in ma],
                               "chg": {k: round(float(r.iloc[-1] / r.iloc[-1 - n] - 1) * 100, 1) for k, n in (("w1", 5), ("w4", 20), ("w13", 63)) if len(r) > n},
                               "vs_ma50": None if pd.isna(ma.iloc[-1]) else round(float(r.iloc[-1] / ma.iloc[-1] - 1) * 100, 1),
                               "hi_1y": bool(r.iloc[-1] >= r.max() * 0.999)}
    for t in list(stocks) + ["CIBR", "HACK", "BUG"]:
        if t in out and all(out[t][k] is not None and out[base][k] is not None for k in ("w1", "w4", "w13")):
            res["excess"][t] = {k: round(out[t][k] - out[base][k], 1) for k in ("w1", "w4", "w13")}
    return res


def main():
    cfg = json.load(open(os.path.join(HERE, "settings.json"), encoding="utf-8"))
    syms = [t for g in cfg["groups"] for t in g["tickers"]] + [b[0] for b in cfg["benchmarks"]]
    out, err = {}, {}

    def one(s):
        try:
            df = yahoo_daily(s)
            SER[s] = df["c"]
            return s, metrics(df), None
        except Exception as e:  # noqa: BLE001
            return s, None, str(e)[:120]

    with ThreadPoolExecutor(6) as ex:
        for s, m, e in ex.map(one, syms):
            if m:
                out[s] = m
            else:
                err[s] = e
    if "QQQ" not in out:
        sys.exit(f"benchmark missing: {err}")
    week = out["QQQ"]["last"]
    stale_syms = [s for s, m in out.items() if m["last"] != week]
    for s in stale_syms:
        err[s] = f"last {out.pop(s)['last']} != {week}"
    stocks = [t for g in cfg["groups"] if g["name"] != "ETF" for t in g["tickers"] if t in out]
    avg = lambda k: round(sum(out[t][k] for t in stocks if out[t][k] is not None) / max(1, len([t for t in stocks if out[t][k] is not None])), 1)  # noqa: E731
    age = (dt.datetime.now(dt.timezone.utc).date() - dt.date.fromisoformat(week)).days
    d = {"week": week, "week_start": out["QQQ"]["first_of_week"], "stale": age > 5, "errors": err, "groups": cfg["groups"],
         "benchmarks": cfg["benchmarks"], "m": out,
         "basket": {"n": len(stocks), "w1": avg("w1"), "w4": avg("w4"),
                    "above50": len([t for t in stocks if (out[t]["vs50"] or 0) > 0]),
                    "above200": len([t for t in stocks if (out[t]["vs200"] or 0) > 0]),
                    "overbought": [t for t in stocks if out[t]["rsi"] >= 70],
                    "oversold": [t for t in stocks if out[t]["rsi"] <= 30],
                    "near_high": [t for t in stocks if out[t]["from_high"] >= -5],
                    "below50": [t for t in stocks if (out[t]["vs50"] or 0) < 0]}}
    d["val"], d["val_errors"] = valuations(stocks)
    d["rs"] = rel_strength(stocks, out)
    odir = os.path.join(HERE, "out", week)
    os.makedirs(odir, exist_ok=True)
    json.dump(d, open(os.path.join(odir, "data.json"), "w"), ensure_ascii=False, indent=1)
    print(f"week={week} (start {d['week_start']}) stale={d['stale']} errors={err}")
    print(f"basket n={len(stocks)} w1={d['basket']['w1']} w4={d['basket']['w4']} above50={d['basket']['above50']} above200={d['basket']['above200']}")
    print("sym    close    1w    4w    1y  fromHi  vs50 vs200 RSI volx")
    for s in syms:
        if s in out:
            m = out[s]
            print(f"{s:<5}{m['close']:>8}{m['w1']!s:>6}{m['w4']!s:>6}{m['y1']!s:>6}{m['from_high']:>7}{m['vs50']!s:>6}{m['vs200']!s:>6}{m['rsi']:>4.0f}{m['vol_ratio']!s:>5}")


    print(f"valuation errors={d['val_errors']}")
    if d["rs"]:
        for k, v in d["rs"]["series"].items():
            print(f"RS vs SMH {k}: ratio chg {v['chg']} vs_ma50={v['vs_ma50']} 1y_high={v['hi_1y']}")
    print("sym   fwdPE    EPSg   PEG  EV/S  revG  tgtGap  FY1end  flag")
    for s, v in sorted(d["val"].items(), key=lambda kv: kv[1]["peg"] if kv[1]["peg"] is not None else 99):
        print(f"{s:<5}{v['pe']!s:>6}{v['g']!s:>8}{v['peg']!s:>6}{v['ev_sales']!s:>6}{v['rev_g']!s:>6}{v['target_gap']!s:>8}  {v['fy1_end']}  {v['flag'] or ''} {v['g_basis'] or ''}")


if __name__ == "__main__":
    main()
