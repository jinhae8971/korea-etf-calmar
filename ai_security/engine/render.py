# -*- coding: utf-8 -*-
"""Telegram text + one chart for the AI security weekly brief.  render.main(week, narrative_path) -> (data, narrative, text, caption)"""
import html, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = "https://jinhae8971.github.io/korea-etf-calmar/ai-security/"
e = html.escape


def sg(v):
    return "n/a" if v is None else f"{v:+.1f}"


def md(s):
    return f"{int(s[5:7])}/{int(s[8:10])}"


def text(d, n):
    """Short text only: what happened and what to watch. Numbers and indicators are carried by the charts (2027-01-02 rule)."""
    L = [f"<b>AI 보안 수혜주 주간</b> {md(d['week_start'])}~{md(d['week'])} 종가", e(n["headline"]), "", "<b>소식</b>"]
    L += [f"- {e(x)}" for x in n["news"][:4]]
    if n.get("read"):
        L += ["", "<b>해석</b>"] + [f"- {e(x)}" for x in n["read"][:2]]
    L += ["", "<b>다음 주 확인</b>"] + [f"- {e(x)}" for x in n["next"][:3]]
    L += ["", f"<a href=\"{PAGE}{d['week']}/\">종목별 표·출처</a> · 매수·매도 추천이 아닌 참고 자료"]
    return "\n".join(L)


def val_lines(d):
    v = d.get("val") or {}
    ok = sorted([(t, x) for t, x in v.items() if x.get("peg")], key=lambda kv: kv[1]["peg"])
    if not ok:
        return []
    f = lambda t, x: f"{t} {x['peg']:.1f}"  # noqa: E731
    low = [f(t, x) for t, x in ok if x["peg"] < 2]
    mid = [f(t, x) for t, x in ok if 2 <= x["peg"] < 3]
    high = [f(t, x) for t, x in ok if x["peg"] >= 3]
    na = [f"{t}({x['flag']})" for t, x in v.items() if not x.get("peg")]
    L = ["", "<b>이익 대비 주가</b> (PEG = 선행 PER ÷ EPS 성장률, 낮을수록 이익 대비 쌈)",
         f"- 2 미만: {', '.join(low) or '없음'}", f"- 2~3: {', '.join(mid) or '없음'}", f"- 3 이상: {', '.join(high) or '없음'}"]
    if na:
        L.append(f"- 맵 제외: {', '.join(na)}")
    return L


def rs_lines(d):
    rs = d.get("rs")
    if not rs or "CIBR" not in rs["series"]:
        return []
    c = rs["series"]["CIBR"]
    ex = rs["excess"]
    q = {"주도 지속": [], "주도 둔화": [], "반등 시작": [], "열위": []}
    for t, x in ex.items():
        if t in ("CIBR", "HACK", "BUG"):
            continue
        q["주도 지속" if x["w4"] >= 0 and x["w1"] >= 0 else "주도 둔화" if x["w4"] >= 0 else "반등 시작" if x["w1"] >= 0 else "열위"].append(t)
    L = ["", f"<b>반도체(SMH) 대비 강도</b>",
         f"- CIBR÷SMH 비율: 1주 {sg(c['chg'].get('w1'))}%, 4주 {sg(c['chg'].get('w4'))}%, 13주 {sg(c['chg'].get('w13'))}% · 50일 평균 대비 {sg(c['vs_ma50'])}%" + (" · 1년 최고" if c["hi_1y"] else "")]
    L.append("- " + " / ".join(f"{k} {len(v)}" + (f"({', '.join(v)})" if 0 < len(v) <= 4 else "") for k, v in q.items()))
    return L


def _font():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    for f in fm.findSystemFonts():
        if "NotoSansCJK-Regular" in f:
            fm.fontManager.addfont(f)
            plt.rcParams["font.family"] = fm.FontProperties(fname=f).get_name()
            break
    plt.rcParams["axes.unicode_minus"] = False
    return plt


NAVY, ORANGE, GREY = "#1D2B4F", "#E8590C", "#9AA3B2"


def scorecard(d, path):
    """One-glance signal board: rows = tickers, columns = indicators, cell shade = strength (navy) or caution (orange)."""
    plt = _font()
    m, v = d["m"], d.get("val") or {}
    ex = (d.get("rs") or {}).get("excess", {})
    rows = [(g["name"], t) for g in d["groups"] for t in g["tickers"] if t in m]
    cols = ["1주 %", "4주 %", "SMH 대비\n4주 %p", "RSI", "52주 고점\n대비 %", "50일선\n대비 %", "PEG", "목표가\n대비 %"]
    fig, ax = plt.subplots(figsize=(8, 0.42 * len(rows) + 1.6), dpi=150)
    ax.set_xlim(-1.9, len(cols)); ax.set_ylim(len(rows), -1.2); ax.axis("off")
    for j, c in enumerate(cols):
        ax.text(j + 0.5, -0.55, c, ha="center", va="center", fontsize=8.5, color="#333", weight="bold")
    def shade(kind, x):
        if x is None:
            return "#f2f3f6", "#889"
        if kind == "ret":                      # stronger = deeper navy, negative = orange
            a = min(abs(x) / 40, 1)
            return ((29/255, 43/255, 79/255, 0.12 + 0.75 * a) if x >= 0 else (232/255, 89/255, 12/255, 0.15 + 0.7 * min(abs(x) / 15, 1))), ("white" if a > 0.45 and x >= 0 else "#1b2233")
        if kind == "rsi":
            return ((232/255, 89/255, 12/255, 0.25 + 0.6 * min((x - 70) / 15, 1)), "#1b2233") if x >= 70 else (((29/255, 43/255, 79/255, 0.55), "white") if x <= 30 else ("#f2f3f6", "#1b2233"))
        if kind == "peg":
            return ((232/255, 89/255, 12/255, 0.2 + 0.6 * min((x - 3) / 5, 1)), "#1b2233") if x >= 3 else (((29/255, 43/255, 79/255, 0.55), "white") if x < 2 else ("#f2f3f6", "#1b2233"))
        if kind == "tgt":                      # price above mean target = caution
            return ((232/255, 89/255, 12/255, 0.15 + 0.6 * min(abs(x) / 30, 1)), "#1b2233") if x < 0 else ((29/255, 43/255, 79/255, 0.45), "white")
        if kind == "hi":
            return ((29/255, 43/255, 79/255, 0.55), "white") if x >= -5 else ("#f2f3f6", "#1b2233")
        return "#f2f3f6", "#1b2233"
    last = None
    for i, (g, t) in enumerate(rows):
        if g != last:
            ax.text(-1.85, i + 0.5, g, fontsize=8, color="#667", va="center"); last = g
            if i:
                ax.plot([-1.9, len(cols)], [i, i], color="#c9ced8", lw=0.8)
        ax.text(-0.12, i + 0.5, t, fontsize=9.5, weight="bold", ha="right", va="center", color="#1b2233")
        x, vv = m[t], v.get(t, {})
        cells = [("ret", x["w1"], "{:+.1f}"), ("ret", x["w4"], "{:+.1f}"), ("ret", ex.get(t, {}).get("w4"), "{:+.1f}"), ("rsi", x["rsi"], "{:.0f}"),
                 ("hi", x["from_high"], "{:+.1f}"), ("ret", x["vs50"], "{:+.1f}"), ("peg", vv.get("peg"), "{:.1f}"), ("tgt", vv.get("target_gap"), "{:+.1f}")]
        for j, (k, val, f) in enumerate(cells):
            bg, fg = shade(k, val)
            ax.add_patch(plt.Rectangle((j + 0.04, i + 0.06), 0.92, 0.88, color=bg, lw=0))
            lab = f.format(val) if val is not None else ("제외" if k == "peg" and t in v else "n/a")
            ax.text(j + 0.5, i + 0.5, lab, ha="center", va="center", fontsize=8.8, color=fg)
    ax.set_title(f"AI 보안 수혜주 신호판 ({d['week']} 종가): 남색 = 강세·이익 대비 쌈, 주황 = 과열·이익 대비 비쌈", fontsize=10, loc="left")
    fig.text(0.01, 0.005, "RSI 70 이상 주황, PEG 3 이상 주황·2 미만 남색, 목표가 대비 음수 = 현재가가 컨센서스 평균 목표가보다 높음", fontsize=7.3, color="#556")
    fig.tight_layout(rect=(0, 0.025, 1, 1)); fig.savefig(path); plt.close(fig)
    return True


def valmap(d, path):
    """2D map: x = consensus EPS growth, y = forward P/E (log). PEG 1/2/3 guide lines split cheap vs expensive for the growth."""
    v = {t: x for t, x in (d.get("val") or {}).items() if x.get("peg")}
    if len(v) < 3:
        return False
    plt = _font()
    import numpy as np
    fig, ax = plt.subplots(figsize=(8, 6.4), dpi=150)
    gmax = max(x["g"] for x in v.values()) * 1.18
    pmin, pmax = min(x["pe"] for x in v.values()) * 0.75, max(x["pe"] for x in v.values()) * 1.35
    xs = np.linspace(2, gmax, 100)
    ax.fill_between(xs, 3 * xs, pmax * 3, color=ORANGE, alpha=0.07, lw=0)
    ax.fill_between(xs, pmin / 3, 1 * xs, color=NAVY, alpha=0.06, lw=0)
    for k in (1, 2, 3):
        ax.plot(xs, k * xs, color="#667", lw=0.9, ls="--")
        xl = gmax * 0.97
        if pmin < k * xl < pmax:
            ax.text(xl, k * xl * 1.04, f"PEG {k}", fontsize=8, color="#556", ha="right", va="bottom")
        else:
            yl = pmax * 0.9
            ax.text(yl / k, yl, f"PEG {k}", fontsize=8, color="#556", ha="left", va="top")
    for t, x in v.items():
        c = ORANGE if x["peg"] >= 3 else NAVY
        ax.scatter(x["g"], x["pe"], s=58, color=c, zorder=3)
        ax.annotate(t + ("*" if x.get("g_basis") == "1y" else ""), (x["g"], x["pe"]), xytext=(6, 4), textcoords="offset points", fontsize=9.5, color=c, weight="bold")
    ax.set_yscale("log"); ax.set_ylim(pmin, pmax); ax.set_xlim(0, gmax)
    ticks = [t for t in (10, 15, 20, 30, 50, 75, 100, 150, 200, 300) if pmin <= t <= pmax]
    ax.set_yticks(ticks); ax.set_yticklabels([str(t) for t in ticks]); ax.minorticks_off()
    ax.set_xlabel("EPS 성장률 (컨센서스, 최근 확정 회계연도 → 다음 회계연도 연평균 %)", fontsize=9)
    ax.set_ylabel("선행 PER (현재가 ÷ 다음 회계연도 EPS 추정, 로그)", fontsize=9)
    ax.set_title(f"이익 대비 주가 맵: 위·왼쪽일수록 이익 대비 비쌈 ({d['week']} 종가)", fontsize=11, loc="left")
    ax.text(0.02, 0.97, "PEG 3 이상: 성장 대비 비싼 구간", transform=ax.transAxes, fontsize=8.5, color=ORANGE, va="top")
    ax.text(0.98, 0.03, "PEG 1 미만: 성장 대비 싼 구간", transform=ax.transAxes, fontsize=8.5, color=NAVY, ha="right")
    ex = [f"{t}({x['flag']})" for t, x in (d.get("val") or {}).items() if not x.get("peg")]
    note = "비GAAP 컨센서스(Yahoo Finance) 기준, 회계연도 종료월은 종목마다 다름. * 기준 연도 적자로 1년 성장률 사용."
    if ex:
        note += "\n맵 제외: " + ", ".join(ex)
    fig.text(0.01, 0.005, note, fontsize=7.5, color="#556", va="bottom")
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.grid(True, which="major", color="#e6e9ef", lw=0.6)
    fig.tight_layout(rect=(0, 0.05, 1, 1)); fig.savefig(path); plt.close(fig)
    return True


def rsmap(d, path):
    """Cyber vs SMH: left = ratio lines (rebased 100), right = 2D map of excess return vs SMH (x 4w, y 1w)."""
    rs = d.get("rs")
    if not rs or not rs["series"]:
        return False
    plt = _font()
    import datetime as dt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 9.4), dpi=150, gridspec_kw={"height_ratios": [1, 1.25]})
    for (name, sr), col in zip(rs["series"].items(), (NAVY, ORANGE)):
        x = [dt.date.fromisoformat(z) for z in sr["d"]]
        a1.plot(x, sr["v"], color=col, lw=1.8, label=f"{name} ÷ SMH")
        if name == "CIBR":
            a1.plot(x, sr["ma50"], color=GREY, lw=1, ls="--", label="CIBR ÷ SMH 50일 평균")
    a1.axhline(100, color="#333", lw=0.6)
    a1.set_title(f"사이버 보안 ÷ 반도체(SMH) 상대 강도, 1년 전 = 100 ({d['week']} 종가)", fontsize=11, loc="left")
    a1.legend(fontsize=8.5, frameon=False, loc="upper left"); a1.grid(True, color="#e6e9ef", lw=0.6)
    ex = rs["excess"]
    etf = {"CIBR", "HACK", "BUG"}
    ex = {t: x for t, x in ex.items() if t not in ("HACK", "BUG")}
    for t, x in ex.items():
        c = GREY if t in etf else (NAVY if x["w1"] >= 0 else ORANGE)
        a2.scatter(x["w4"], x["w1"], s=52, color=c, zorder=3)
        a2.annotate(t, (x["w4"], x["w1"]), xytext=(5, 4), textcoords="offset points", fontsize=9, color=c, weight="bold")
    a2.axhline(0, color="#333", lw=0.8); a2.axvline(0, color="#333", lw=0.8)
    xl = max(abs(x["w4"]) for x in ex.values()) * 1.15; yl = max(abs(x["w1"]) for x in ex.values()) * 1.2
    a2.set_xlim(min(-xl * 0.25, min(x["w4"] for x in ex.values()) - 3), xl); a2.set_ylim(min(-yl * 0.3, min(x["w1"] for x in ex.values()) - 2), yl)
    kw = dict(transform=a2.transAxes, fontsize=8.5, color="#556")
    a2.text(0.98, 0.97, "주도 지속", ha="right", va="top", **kw); a2.text(0.98, 0.02, "주도 둔화", ha="right", va="bottom", **kw)
    a2.text(0.02, 0.97, "반등 시작", ha="left", va="top", **kw); a2.text(0.02, 0.02, "열위", ha="left", va="bottom", **kw)
    a2.set_xlabel("4주 SMH 대비 초과수익 (%p)", fontsize=9); a2.set_ylabel("1주 SMH 대비 초과수익 (%p)", fontsize=9)
    a2.set_title("종목별 SMH 대비 초과수익 맵", fontsize=10.5, loc="left"); a2.grid(True, color="#e6e9ef", lw=0.6)
    for ax in (a1, a2):
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)
    return True


def chart(d, path):
    plt = _font()
    m = d["m"]
    syms = [t for g in d["groups"] for t in g["tickers"] if t in m] + [s for s, _ in d["benchmarks"] if s in m]
    syms.sort(key=lambda t: m[t]["w4"] or 0)
    bench = {s for s, _ in d["benchmarks"]}
    fig, ax = plt.subplots(figsize=(8, 0.34 * len(syms) + 1.4), dpi=150)
    y = range(len(syms))
    ax.barh(y, [m[t]["w4"] for t in syms], color=["#9AA3B2" if t in bench else "#1D2B4F" for t in syms], height=0.62, label="4주")
    ax.scatter([m[t]["w1"] for t in syms], y, color="#E8590C", zorder=3, s=26, label="1주")
    for i, t in enumerate(syms):
        ax.text(max(m[t]["w4"], m[t]["w1"], 0) + 1.2, i, f"RSI {m[t]['rsi']:.0f} · 고점 대비 {m[t]['from_high']:+.1f}%", va="center", fontsize=7.5, color="#444")
    ax.set_yticks(list(y)); ax.set_yticklabels(syms, fontsize=9)
    ax.axvline(0, color="#333", lw=0.8)
    ax.set_xlim(min(-8, min(m[t]["w4"] for t in syms) - 3), max(m[t]["w4"] for t in syms) + 26)
    ax.set_title(f"AI 보안 수혜주 4주 등락(막대)과 1주 등락(점), {d['week']} 종가 기준 %", fontsize=10.5, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    fig.tight_layout(); fig.savefig(path); plt.close(fig)


def valtable(d):
    v = d.get("val") or {}
    nn = lambda x, f="{:.1f}": "n/a" if x is None else f.format(x)  # noqa: E731
    rows = "".join(f"<tr><td>{x.get('flag') or ''}</td><td><b>{t}</b></td><td>{nn(x['pe'])}</td><td>{nn(x['g'])}</td><td>{nn(x['peg'], '{:.2f}')}</td>"
                   f"<td>{nn(x['ev_sales'])}</td><td>{nn(x['rev_g'])}</td><td>{nn(x['target_gap'], '{:+.1f}')}</td><td>{x.get('fy1_end') or ''}</td><td>{x.get('analysts') or ''}</td></tr>"
                   for t, x in sorted(v.items(), key=lambda kv: kv[1]["peg"] if kv[1].get("peg") else 99))
    return ("<div class='tw'><table><tr><th>비고</th><th>종목</th><th>선행 PER</th><th>EPS 성장률%</th><th>PEG</th><th>EV/매출</th><th>매출 성장률%</th>"
            "<th>평균 목표가 대비%</th><th>추정 회계연도 말</th><th>추정 기관 수</th></tr>" + rows + "</table></div>"
            "<small>비GAAP 컨센서스(Yahoo Finance). 선행 PER = 현재가 ÷ 다음 회계연도 EPS 추정. EPS 성장률 = 최근 확정 회계연도에서 다음 회계연도까지 연평균(기준 연도 적자면 1년). "
            "평균 목표가 대비가 음수면 현재가가 목표가 평균보다 높다는 뜻. 추정치가 서로 맞지 않는 종목은 맵에서 제외.</small>")


def page(d, n):
    m = d["m"]
    rows = ""
    for g in d["groups"] + [{"name": "비교", "tickers": [s for s, _ in d["benchmarks"]]}]:
        for t in g["tickers"]:
            if t in m:
                x = m[t]
                rows += (f"<tr><td>{e(g['name'])}</td><td><b>{t}</b></td><td>{x['close']}</td><td>{sg(x['w1'])}</td><td>{sg(x['w4'])}</td>"
                         f"<td>{sg(x['y1'])}</td><td>{sg(x['from_high'])}</td><td>{sg(x['vs50'])}</td><td>{sg(x['vs200'])}</td><td>{x['rsi']:.0f}</td><td>{x['vol_ratio']}</td></tr>")
    src = "".join(f"<li><a href='{e(s['u'])}'>{e(s['t'])}</a></li>" for s in n.get("sources", []))
    sec = lambda h, xs: f"<h2>{h}</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in xs) + "</ul>"  # noqa: E731
    return ("<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>AI 보안 수혜주 주간 {d['week']}</title><style>body{{font-family:'Noto Sans KR',sans-serif;max-width:860px;margin:24px auto;padding:0 14px;color:#1b2233;line-height:1.6}}"
            "table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid #dde1e8;padding:5px 6px;text-align:right}td:nth-child(-n+2),th:nth-child(-n+2){text-align:left}"
            "h1{font-size:22px}h2{font-size:16px;margin-top:26px;color:#1D2B4F}img{max-width:100%}.tw{overflow-x:auto}small{color:#667}</style>"
            f"<h1>AI 보안 수혜주 주간 · {d['week']} 종가</h1><p>{e(n['headline'])}</p><img src='scorecard.png' alt='신호판'><img src='chart.png' alt='4주·1주 등락'>"
            + ("<h2>이익 대비 주가 맵</h2><img src='valmap.png' alt='선행 PER과 EPS 성장률'>" + valtable(d) if d.get("_valmap") else "")
            + ("<h2>반도체(SMH) 대비 강도</h2><img src='rs_smh.png' alt='SMH 대비 상대 강도'>" if d.get("_rsmap") else "") +
            "<h2>종목별 지표</h2><div class='tw'><table><tr><th>구분</th><th>종목</th><th>종가</th><th>1주%</th><th>4주%</th><th>1년%</th><th>52주 고점 대비%</th><th>50일선 대비%</th><th>200일선 대비%</th><th>RSI14</th><th>거래량 배수</th></tr>"
            f"{rows}</table></div><small>1주 5거래일, 4주 20거래일, 1년 252거래일. 거래량 배수는 최근 5일 평균 ÷ 그 앞 20일 평균.</small>"
            + sec("이번 주 소식", n["news"]) + sec("해석", n.get("read", [])) + sec("다음 주 확인", n["next"])
            + f"<h2>출처</h2><ul>{src}</ul><p><small>매수·매도 추천이 아닌 참고 자료입니다. 투자 판단과 책임은 본인에게 있습니다.</small></p></html>")


def main(week, narrative_path):
    odir = os.path.join(HERE, "out", week)
    d = json.load(open(os.path.join(odir, "data.json"), encoding="utf-8"))
    n = json.load(open(narrative_path, encoding="utf-8"))
    t = text(d, n)
    chart(d, os.path.join(odir, "chart.png"))
    scorecard(d, os.path.join(odir, "scorecard.png"))
    d["_valmap"] = valmap(d, os.path.join(odir, "valmap.png"))
    d["_rsmap"] = rsmap(d, os.path.join(odir, "rs_smh.png"))
    open(os.path.join(odir, "telegram.html"), "w", encoding="utf-8").write(t)
    open(os.path.join(odir, "index.html"), "w", encoding="utf-8").write(page(d, n))
    return d, n, t, f"<b>AI 보안 수혜주 주간</b> {md(d['week_start'])}~{md(d['week'])} · 신호판, 이익 대비 주가 맵, SMH 대비 강도, 등락"


if __name__ == "__main__":
    import sys
    print(main(sys.argv[1], sys.argv[2])[2])
