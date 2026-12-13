"""삼성전자 영업이익 사이클 차트 (1080px, 어두운 배경 — 전략 봇 다른 브리프와 같은 팔레트). 한글 글꼴이 없으면 영어 라벨."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402

SURF, INK, INK2, MUTED, GRID = "#1a1a19", "#f0efec", "#c3c2b7", "#8f8e86", "#33332f"
BLUE, RED, ORANGE, BAR, EST = "#3987e5", "#e06c5a", "#c98500", "#4a5f7a", "#2c3e55"


def _font() -> bool:
    ok = False
    for f in fm.findSystemFonts():
        if "NotoSansCJK" in f or "NotoSansKR" in f:
            try:
                fm.fontManager.addfont(f); ok = True
            except Exception:  # noqa: BLE001
                pass
    have = {f.name for f in fm.fontManager.ttflist}
    fams = [n for n in ("Noto Sans CJK KR", "Noto Sans KR", "Noto Sans CJK JP") if n in have]
    ok = ok and bool(fams)
    plt.rcParams.update({"font.family": fams + ["DejaVu Sans"], "axes.unicode_minus": False, "figure.facecolor": SURF,
                         "axes.facecolor": SURF, "savefig.facecolor": SURF, "text.color": INK, "axes.labelcolor": INK2,
                         "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID, "grid.color": GRID,
                         "grid.linewidth": 0.6, "font.size": 11})
    return ok


def _x(ym: str) -> float:
    return int(ym[:4]) + (int(ym[5:7]) - 0.5) / 12


def render(path, a, monthly, shares, ops_act, est) -> None:
    ko = _font()
    T = (lambda k, e: k) if ko else (lambda k, e: e)
    fig, ax = plt.subplots(3, 1, figsize=(10.8, 12.4), dpi=100, sharex=True, gridspec_kw={"height_ratios": [1.25, 1, 0.9], "hspace": 0.16})
    m = [p for p in monthly if p[0] >= "2009-01"]
    xs = [_x(p[0]) for p in m]
    ax[0].plot(xs, [p[1] for p in m], color=INK, lw=1.6)
    ax[0].set_yscale("log")
    for r in a["pivots"]:
        c = RED if r["kind"] == "H" else BLUE
        ax[0].scatter([_x(r["ym"])], [r["price"]], color=c, s=46, zorder=5)
        ax[0].annotate(f"{r['ym'][2:]}\n{r['price'] / 1000:,.0f}k", (_x(r["ym"]), r["price"]), textcoords="offset points",
                       xytext=(0, 9 if r["kind"] == "H" else -26), ha="center", fontsize=8.5, color=c)
    ax[0].scatter([xs[-1]], [m[-1][1]], color=ORANGE, s=52, zorder=6)
    ax[0].annotate(f"{m[-1][1]:,.0f}", (xs[-1], m[-1][1]), textcoords="offset points", xytext=(-6, -16), ha="right", fontsize=10, color=ORANGE, weight="bold")
    ax[0].set_title(T("삼성전자 주가(월 종가, 로그) — 빨강 고점 · 파랑 저점", "Samsung Electronics price (monthly, log) - red highs / blue lows"), loc="left", fontsize=12.5, weight="bold")
    from matplotlib.ticker import FuncFormatter
    ax[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v / 1000:,.0f}k")); ax[0].yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))

    qs = sorted(set(ops_act) | set(est))
    qx = [i / 4 + 0.125 for i in qs]
    allops = dict(ops_act); allops.update(est)
    ax[1].bar(qx, [allops[i] for i in qs], width=0.2, color=[EST if i in est else BAR for i in qs], edgecolor=[ORANGE if i in est else BAR for i in qs], linewidth=0.8)
    ax[1].set_ylabel(T("분기 영업이익(조원)", "Quarterly OP (KRW tn)"))
    a2 = ax[1].twinx()
    ys = {s["q"]: s["yoy"] for s in a["series"]}
    yy = [(i / 4 + 0.125, max(-100, min(300, ys.get(f"{i // 4}Q{i % 4 + 1}")))) for i in qs if ys.get(f"{i // 4}Q{i % 4 + 1}") is not None]
    a2.plot([p[0] for p in yy], [p[1] for p in yy], color=ORANGE, lw=1.7)
    a2.axhline(0, color=MUTED, lw=0.8, ls="--"); a2.set_ylim(-110, 320)
    a2.set_ylabel(T("증가율 YoY(%, ±300 절단)", "YoY growth (%, clipped)"), color=ORANGE); a2.tick_params(axis="y", colors=ORANGE)
    for sp in a2.spines.values():
        sp.set_color(GRID)
    for r in a["pivots"]:
        ax[1].axvline(_x(r["ym"]), color=RED if r["kind"] == "H" else BLUE, lw=0.8, alpha=0.55, ls=":")
    ax[1].set_title(T("분기 영업이익(막대)과 증가율(선) — 세로선은 주가 고점·저점", "Quarterly OP (bars) and YoY growth (line) - vertical lines = price highs/lows"), loc="left", fontsize=12.5, weight="bold")

    mult = []
    for ym, px in m:
        i = int(ym[:4]) * 4 + (int(ym[5:7]) - 1) // 3 - 1
        v = [ops_act.get(i - k) for k in range(4)]
        if all(x is not None for x in v) and sum(v) > 0:
            mult.append((_x(ym), min(30, px / (sum(v) * 1e12 / shares))))
    ax[2].plot([p[0] for p in mult], [p[1] for p in mult], color=INK2, lw=1.5)
    lm = a["low_mults"]
    if lm:
        ax[2].axhspan(lm[0], lm[-1], color=BLUE, alpha=0.14)
        ax[2].axhline(sorted(lm)[len(lm) // 2] if len(lm) % 2 else (sorted(lm)[len(lm) // 2 - 1] + sorted(lm)[len(lm) // 2]) / 2, color=BLUE, lw=0.9, ls="--")
    ax[2].scatter([mult[-1][0]], [mult[-1][1]], color=ORANGE, s=52, zorder=6)
    ax[2].annotate(f"{a['mult_now']:.1f}x", (mult[-1][0], mult[-1][1]), textcoords="offset points", xytext=(-8, 8), ha="right", color=ORANGE, weight="bold")
    ax[2].set_ylim(0, 31)
    ax[2].set_title(T("P/OP 배수(주가 ÷ 최근 4분기 주당 영업이익, 30배 절단) — 파란 띠는 과거 주가 저점 때 배수 범위",
                      "P/OP multiple (price / TTM OP per share, capped 30x) - band = multiples at past lows"), loc="left", fontsize=12.5, weight="bold")
    for x in ax:
        x.grid(True, axis="y"); x.set_axisbelow(True)
        for s in ("top", "right"):
            x.spines[s].set_visible(False)
    ax[2].set_xlim(2009, xs[-1] + 1.4)
    ax[2].set_xticks(range(2010, int(xs[-1]) + 2, 2))
    fig.text(0.012, 0.008, T("데이터 Yahoo Finance · 네이버 금융 · 주황 테두리 막대는 컨센서스 추정", "Data Yahoo Finance, Naver Finance - outlined bars = consensus"), color=MUTED, fontsize=9)
    fig.subplots_adjust(left=0.075, right=0.925, top=0.965, bottom=0.05)
    fig.savefig(path); plt.close(fig)
