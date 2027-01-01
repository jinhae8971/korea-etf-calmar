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
    m, b = d["m"], d["basket"]
    bm = " · ".join(f"{name} {sg(m[s]['w1'])}%" for s, name in d["benchmarks"] if s in m)
    L = [f"<b>AI 보안 수혜주 주간</b> {md(d['week_start'])}~{md(d['week'])} 종가", e(n["headline"]), "",
         f"<b>한 주 등락</b> (5거래일, 괄호는 4주)",
         f"바스켓 {b['n']}종목 평균 {sg(b['w1'])}% ({sg(b['w4'])}%) / {bm}"]
    for g in d["groups"]:
        ts = sorted([t for t in g["tickers"] if t in m], key=lambda t: -(m[t]["w1"] or 0))
        L.append(f"{g['name']}: " + " · ".join(f"{t} {sg(m[t]['w1'])} ({sg(m[t]['w4'])})" for t in ts))
    L += ["", "<b>이번 주 소식</b>"] + [f"- {e(x)}" for x in n["news"]]
    L += ["", "<b>판단 지표</b>",
          f"- 50일선 위 {b['above50']}/{b['n']}, 200일선 위 {b['above200']}/{b['n']}",
          f"- RSI 70 이상(과열권): {', '.join(f'{t} {m[t]['rsi']:.0f}' for t in sorted(b['overbought'], key=lambda t: -m[t]['rsi'])) or '없음'}",
          f"- 52주 고점 5% 이내: {len(b['near_high'])}/{b['n']}",
          f"- 50일선 아래: {', '.join(b['below50']) or '없음'}"]
    L += [f"- {e(x)}" for x in n.get("read", [])]
    L += ["", "<b>다음 주 확인</b>"] + [f"- {e(x)}" for x in n["next"]]
    L += ["", f"<a href=\"{PAGE}{d['week']}/\">종목별 표·출처</a> · 매수·매도 추천이 아닌 참고 자료"]
    return "\n".join(L)


def chart(d, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    for f in fm.findSystemFonts():
        if "NotoSansCJK-Regular" in f:
            fm.fontManager.addfont(f)
            plt.rcParams["font.family"] = fm.FontProperties(fname=f).get_name()
            break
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
            f"<h1>AI 보안 수혜주 주간 · {d['week']} 종가</h1><p>{e(n['headline'])}</p><img src='chart.png' alt='4주·1주 등락'>"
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
    open(os.path.join(odir, "telegram.html"), "w", encoding="utf-8").write(t)
    open(os.path.join(odir, "index.html"), "w", encoding="utf-8").write(page(d, n))
    return d, n, t, f"<b>AI 보안 수혜주 주간</b> {md(d['week_start'])}~{md(d['week'])} · 4주(막대)와 1주(점) 등락"


if __name__ == "__main__":
    import sys
    print(main(sys.argv[1], sys.argv[2])[2])
