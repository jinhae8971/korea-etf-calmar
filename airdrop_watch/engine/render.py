# -*- coding: utf-8 -*-
"""퍼프 에어드랍 감시 — 카드 1장 + 짧은 본문 + 페이지.  render.main(date, narrative_path) -> (data, narrative, text, caption)
전략 채널 규칙(2027-01-02): 숫자는 카드에, 본문은 짧게. 매수·매도 추천 없음 — 사실, 가정, 추정값만."""
import html, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = "https://jinhae8971.github.io/korea-etf-calmar/airdrop-watch/"
NAVY, ORANGE, AMBER, GREY, LIGHT = "#1D2B4F", "#E8590C", "#F2B38A", "#8A94A6", "#EEF1F6"
CHIP = {"confirmed": ORANGE, "target": NAVY, "pending": GREY, "none": "#B8BFCC"}
e = html.escape


def md(s):
    return f"{int(s[5:7])}/{int(s[8:10])}"


def usd(v):
    return "n/a" if v is None else (f"${v / 1000:,.1f}K" if v >= 10000 else f"${v:,.0f}")


def krw(v, fx):
    return "" if v is None or not fx else f"₩{v * fx / 1e4:,.0f}만"


def when(v, x):
    if v["status"] == "confirmed":
        return f"{md(v['tge_date'])} · D-{x['dday']}" if x["dday"] >= 0 else f"{md(v['tge_date'])} 완료"
    if v["status"] == "target":
        return f"'{v['tge_date'][2:4]}.{int(v['tge_date'][5:7])} 이전 목표"
    return "날짜 없음"


def card(cfg, d, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    for f in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"):
        if os.path.exists(f):
            fm.fontManager.addfont(f)
    plt.rcParams["font.family"] = ["Noto Sans CJK KR", "Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["text.parse_math"] = False               # "$1,093 ~ $13.7K" 가 수식으로 읽히지 않게
    fx = d["prices"].get("USDTKRW")
    keys = cfg["order"]
    hi = max(d["venues"][k]["high_usd"] or 0 for k in keys) or 1
    fig = plt.figure(figsize=(10, 7.2), dpi=160)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")
    ax.text(4, 94.5, "퍼프 에어드랍 감시", fontsize=21, fontweight="bold", color=NAVY, va="center")
    ax.text(96, 94.5, f"{d['date']} 기준", fontsize=11, color=GREY, va="center", ha="right")
    t = d["total"]
    ax.add_patch(plt.Rectangle((4, 78.5), 92, 11, color=LIGHT, lw=0))
    ax.text(6.5, 86, "보유 포인트 예상 가치 (기준 가정 합계)", fontsize=10.5, color=GREY, va="center")
    ax.text(6.5, 81.6, f"{usd(t['ref'])}   {krw(t['ref'], fx)}", fontsize=21, fontweight="bold", color=NAVY, va="center")
    ax.text(94, 86, f"가정 범위 {usd(t['low'])} ~ {usd(t['high'])}", fontsize=10.5, color=NAVY, va="center", ha="right")
    ax.text(94, 81.6, f"USDT {fx:,.0f}원" if fx else "환율 미수집", fontsize=10, color=GREY, va="center", ha="right")
    for x0, lab in ((4, "거래소"), (22, "토큰 시점"), (41, "우리 포인트"), (58, "예상 가치: 약세 ─ 기준 ─ 강세")):
        ax.text(x0, 74.5, lab, fontsize=9.5, color=GREY, va="center")
    ax.plot([4, 96], [72.5, 72.5], color="#D5DAE3", lw=0.8)
    bx0, bw = 58, 26
    for i, k in enumerate(keys):
        v, x = cfg["venues"][k], d["venues"][k]
        y = 64 - i * 15
        ax.text(4, y + 2, v["name"], fontsize=14.5, fontweight="bold", color=NAVY, va="center")
        ax.text(4, y - 3.2, f"토큰 {v['token']}", fontsize=9.5, color=GREY, va="center")
        ax.text(22, y + 2, v["status_text"], fontsize=10.5, fontweight="bold", color="white", va="center",
                bbox=dict(boxstyle="round,pad=0.35", fc=CHIP[v["status"]], ec="none"))
        ax.text(22, y - 3.2, when(v, x), fontsize=11, fontweight="bold" if v["status"] == "confirmed" else "normal",
                color=ORANGE if v["status"] == "confirmed" else NAVY, va="center")
        ax.text(41, y + 2, f"{x['points']:,.1f}" if x["points"] < 1000 else f"{x['points']:,.0f}", fontsize=13, color=NAVY, va="center")
        stale = (x["points_age_days"] or 0) > 14
        ax.text(41, y - 3.2, f"{md(x['points_as_of'])} 기준" + (" · 갱신 필요" if stale else ""), fontsize=9.5, color=ORANGE if stale else GREY, va="center")
        if x["low_usd"] is not None:
            f = lambda val: bx0 + bw * val / hi  # noqa: E731
            ax.plot([bx0, bx0 + bw], [y + 1, y + 1], color=LIGHT, lw=7, solid_capstyle="butt")
            ax.plot([f(x["low_usd"]), f(x["high_usd"])], [y + 1, y + 1], color=AMBER, lw=7, solid_capstyle="butt")
            ax.plot([f(x["ref_usd"])] * 2, [y - 1.3, y + 3.3], color=NAVY, lw=3)
            ax.text(bx0, y - 3.6, f"{usd(x['low_usd'])} ~ {usd(x['high_usd'])}", fontsize=9.5, color=GREY, va="center")
            ax.text(96, y + 2, usd(x["ref_usd"]), fontsize=14.5, fontweight="bold", color=NAVY, va="center", ha="right")
            ax.text(96, y - 3.2, f"{krw(x['ref_usd'], fx)} · {v['ref']}", fontsize=9.5, color=GREY, va="center", ha="right")
        ax.plot([4, 96], [y - 7.5, y - 7.5], color="#E6E9EF", lw=0.6)
    ax.text(4, 5.8, "가치 = 포인트 × (FDV × 에어드랍 몫 ÷ 총 포인트). FDV와 총 포인트는 가정이고 확정값이 아니에요. Lighter RH는 LIT 풀 × LIT 가격 ÷ 총 포인트.", fontsize=8.3, color=GREY, va="center")
    ax.text(4, 2.8, "굵은 세로선 = 기준 가정. 매수·매도 추천이 아닌 참고 자료.", fontsize=8.3, color=GREY, va="center")
    fig.savefig(path, facecolor="white"); plt.close(fig)


def text(cfg, d, n):
    L = [f"<b>퍼프 에어드랍 감시</b> {md(d['date'])}", e(n["headline"]), "", "<b>확정 여부</b>"]
    for k in cfg["order"]:
        v, x = cfg["venues"][k], d["venues"][k]
        L.append(f"- {v['name']}: {e(n['status'][k])}")
    if n.get("todo"):
        L += ["", "<b>할 일</b>"] + [f"- {e(x)}" for x in n["todo"][:3]]
    L += ["", f"<a href=\"{PAGE}\">가정·출처·추이</a> · 예상 가치는 가정에 따른 추정값"]
    return "\n".join(L)


def page(cfg, d, n, hist, path):
    fx = d["prices"].get("USDTKRW")
    rows, det = [], []
    for k in cfg["order"]:
        v, x = cfg["venues"][k], d["venues"][k]
        rows.append(f"<tr><td><b>{e(v['name'])}</b><br><small>{e(v['token'])}</small></td><td><span class='chip {v['status']}'>{e(v['status_text'])}</span><br><small>{e(when(v, x))}</small></td>"
                    f"<td class='r'>{x['points']:,.1f}<br><small>{x['points_as_of']}{' · 수동 입력' if x['points_manual'] else ''}</small></td>"
                    f"<td class='r'><b>{usd(x['ref_usd'])}</b><br><small>{krw(x['ref_usd'], fx)} · {e(v['ref'])}</small></td><td class='r'>{usd(x['low_usd'])} ~ {usd(x['high_usd'])}</td></tr>")
        sc = "".join(f"<tr><td>{e(s['name'])}{' (기준)' if s['name'] == v['ref'] else ''}</td><td class='r'>{'$%.3g' % s['per_point'] if s['per_point'] is not None else 'n/a'}</td><td class='r'>{usd(s['usd'])}</td></tr>" for s in x["scenarios"])
        det.append(f"<section><h3>{e(v['name'])} <span class='chip {v['status']}'>{e(v['status_text'])}</span></h3><ul>" + "".join(f"<li>{e(f)}</li>" for f in v["facts"]) + "</ul>"
                   f"<table class='s'><tr><th>가정</th><th class='r'>포인트당</th><th class='r'>우리 보유분</th></tr>{sc}</table>"
                   f"<p class='n'>{e(v['total_points_note'])} · 토큰 전환 확률 가정 {v['token_prob']:.0%}(표 값에는 곱하지 않음)" + (f" · {e(v['ref_note'])}" if v.get("ref_note") else "") + "</p>"
                   "<p class='n'>출처: " + " · ".join(f"<a href='{e(u)}'>{e(t)}</a>" for t, u in v["sources"]) + "</p></section>")
    dates = [f"<li><b>{md(dt_)}</b> {e(lab)}</li>" for k in cfg["order"] for dt_, lab in cfg["venues"][k]["key_dates"] if dt_ >= d["date"]]
    hrows = "".join(f"<tr><td>{h['date']}</td><td class='r'>{usd(h['ref'])}</td><td class='r'>{usd(h['low'])} ~ {usd(h['high'])}</td><td class='r'>{h.get('fx') or ''}</td></tr>" for h in hist[-26:][::-1])
    t = d["total"]
    open(path, "w", encoding="utf-8").write(f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>퍼프 에어드랍 감시</title><style>
body{{font-family:-apple-system,'Noto Sans KR',sans-serif;margin:0;background:#F6F7FA;color:#1D2B4F}}main{{max-width:860px;margin:0 auto;padding:16px}}
h1{{font-size:21px;margin:6px 0}}h3{{font-size:16px;margin:0 0 6px}}small,.n{{color:#8A94A6;font-size:12px}}
.kpi{{background:#fff;border-radius:10px;padding:14px 16px;margin:10px 0}}.kpi b{{font-size:26px}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;font-size:14px}}td,th{{padding:8px 10px;border-bottom:1px solid #EEF1F6;text-align:left;vertical-align:top}}.r{{text-align:right}}th{{color:#8A94A6;font-weight:500;font-size:12px}}
.chip{{display:inline-block;padding:2px 8px;border-radius:10px;color:#fff;font-size:12px;font-weight:600}}.confirmed{{background:#E8590C}}.target{{background:#1D2B4F}}.pending{{background:#8A94A6}}.none{{background:#B8BFCC}}
section{{background:#fff;border-radius:10px;padding:14px 16px;margin:10px 0}}ul{{margin:6px 0;padding-left:18px;font-size:14px}}img{{width:100%;border-radius:10px}}table.s{{font-size:13px}}a{{color:#1D2B4F}}
</style><main><h1>퍼프 에어드랍 감시</h1><small>{d['date']} 기준 · 매주 토요일 갱신 · <a href="../hub/">브리프 허브</a></small>
<div class="kpi"><small>보유 포인트 예상 가치 (기준 가정 합계)</small><br><b>{usd(t['ref'])}</b> &nbsp; {krw(t['ref'], fx)} <small>USDT {fx:,.0f}원</small><br><small>가정 범위 {usd(t['low'])} ~ {usd(t['high'])}</small></div>
<table><tr><th>거래소</th><th>토큰 시점</th><th class="r">우리 포인트</th><th class="r">예상 가치(기준)</th><th class="r">범위</th></tr>{''.join(rows)}</table>
<section><h3>이번 주</h3><p>{e(n['headline'])}</p><ul>{''.join(f"<li><b>{e(cfg['venues'][k]['name'])}</b> {e(n['status'][k])}</li>" for k in cfg['order'])}</ul>{('<h3>할 일</h3><ul>' + ''.join(f'<li>{e(x)}</li>' for x in n['todo']) + '</ul>') if n.get('todo') else ''}{('<h3>다가오는 날짜</h3><ul>' + ''.join(dates) + '</ul>') if dates else ''}</section>
<img src="card.png" alt="에어드랍 감시 카드">
<h3 style="margin:16px 0 6px">거래소별 사실과 가정</h3>{''.join(det)}
<section><h3>예상 가치 추이</h3><img src="trend.png" alt="추이"><table class="s"><tr><th>날짜</th><th class="r">기준 합계</th><th class="r">범위</th><th class="r">USDT</th></tr>{hrows}</table></section>
<p class="n">가치 = 포인트 × (FDV × 에어드랍 몫 ÷ TGE 시점 총 포인트). Lighter RH = 포인트 × (1,100만 LIT × LIT 가격 {d['prices'].get('LIT', 0):.2f}달러 ÷ 총 포인트). FDV, 총 포인트, 전환 확률은 가정이며 공식 발표가 나오면 바꿉니다. 매수·매도 추천이 아닌 참고 자료입니다.</p>
<p class="n">이번 주 조사 출처: {' · '.join(f"<a href='{e(s['u'])}'>{e(s['t'])}</a>" for s in n.get('sources', []))}</p></main></html>""")


def trend(hist, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 2.8), dpi=140)
    xs = [h["date"][5:] for h in hist[-26:]]
    ax.fill_between(xs, [h["low"] for h in hist[-26:]], [h["high"] for h in hist[-26:]], color=AMBER, alpha=0.45, lw=0)
    ax.plot(xs, [h["ref"] for h in hist[-26:]], color=NAVY, lw=2, marker="o", ms=4)
    ax.spines[["top", "right"]].set_visible(False); ax.tick_params(labelsize=8, colors=GREY); ax.set_ylim(0)
    ax.yaxis.set_major_formatter(lambda v, _: f"${v / 1000:,.0f}K")
    fig.tight_layout(); fig.savefig(path, facecolor="white"); plt.close(fig)


def main(date, npath):
    cfg = json.load(open(os.path.join(HERE, "venues.json"), encoding="utf-8"))
    odir = os.path.join(HERE, "out", date)
    d = json.load(open(os.path.join(odir, "data.json"), encoding="utf-8"))
    n = json.load(open(npath, encoding="utf-8"))
    hp = os.path.join(HERE, "history.json")
    hist = [h for h in (json.load(open(hp)) if os.path.exists(hp) else []) if h["date"] != date]
    hist.append({"date": date, "ref": round(d["total"]["ref"]), "low": round(d["total"]["low"]), "high": round(d["total"]["high"]), "fx": d["prices"].get("USDTKRW"),
                 "venues": {k: round(x["ref_usd"] or 0) for k, x in d["venues"].items()}})
    hist.sort(key=lambda h: h["date"])
    json.dump(hist, open(hp, "w"), ensure_ascii=False, indent=1)
    card(cfg, d, os.path.join(odir, "card.png")); trend(hist, os.path.join(odir, "trend.png"))
    page(cfg, d, n, hist, os.path.join(odir, "index.html"))
    t = text(cfg, d, n)
    cap = f"<b>퍼프 에어드랍 감시</b> {md(d['date'])} · 기준 합계 {usd(d['total']['ref'])}"
    return d, n, t, cap


if __name__ == "__main__":
    _, _, t, c = main(sys.argv[1], sys.argv[2])
    print(c); print(t); print(len(t), "chars")
