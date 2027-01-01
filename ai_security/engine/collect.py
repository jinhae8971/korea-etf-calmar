# -*- coding: utf-8 -*-
"""AI security beneficiaries weekly brief: collect prices and decision metrics.

python3 collect.py -> out/<week>/data.json + digest on stdout.  <week> = last NY session date.
1w = 5 sessions, 4w = 20 sessions, 1y = 252 sessions (close to close).
"""
import datetime as dt, json, os, sys, time, urllib.parse, urllib.request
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
    return {"close": round(float(s.iloc[-1]), 2), "w1": ret(s, 5), "w4": ret(s, 20), "y1": ret(s, 252),
            "from_high": round((float(s.iloc[-1]) / hi - 1) * 100, 1),
            "vs50": None if not m50 else round((float(s.iloc[-1]) / m50 - 1) * 100, 1),
            "vs200": None if not m200 else round((float(s.iloc[-1]) / m200 - 1) * 100, 1),
            "rsi": round(rsi(s), 0),
            "vol_ratio": None if not v20 else round(float(df["v"].iloc[-5:].mean()) / v20, 2),
            "last": str(s.index[-1].date()), "first_of_week": str(s.index[-5].date())}


def main():
    cfg = json.load(open(os.path.join(HERE, "settings.json"), encoding="utf-8"))
    syms = [t for g in cfg["groups"] for t in g["tickers"]] + [b[0] for b in cfg["benchmarks"]]
    out, err = {}, {}

    def one(s):
        try:
            return s, metrics(yahoo_daily(s)), None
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


if __name__ == "__main__":
    main()
