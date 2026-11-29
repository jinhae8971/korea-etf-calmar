"""가동률 차트 (1080px, 어두운 배경 — 전략 봇 다른 브리프 차트와 같은 팔레트).

러너에 한글 글꼴(fonts-noto-cjk)이 있으면 한글, 없으면 영어 라벨로 그린다(깨진 네모 글자 방지).
"""
from __future__ import annotations

from datetime import date, timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402

SURF, INK, INK2, MUTED, GRID = "#1a1a19", "#f0efec", "#c3c2b7", "#8f8e86", "#33332f"
BLUE, PLAN, TRACK, ORANGE = "#3987e5", "#7f9cc0", "#2c3e55", "#c98500"


def _font() -> bool:
    ok = False
    for f in fm.findSystemFonts():
        if "NotoSansCJK" in f or "NotoSansKR" in f:
            try:
                fm.fontManager.addfont(f)
                ok = True
            except Exception:  # noqa: BLE001
                pass
    have = {f.name for f in fm.fontManager.ttflist}
    fams = [n for n in ("Noto Sans CJK KR", "Noto Sans KR", "Noto Sans CJK JP") if n in have]
    ok = ok and bool(fams)
    fams = fams + ["DejaVu Sans"]
    plt.rcParams.update({"font.family": fams, "axes.unicode_minus": False, "figure.facecolor": SURF, "axes.facecolor": SURF,
                         "savefig.facecolor": SURF, "text.color": INK, "axes.labelcolor": INK2, "xtick.color": MUTED,
                         "ytick.color": MUTED, "axes.edgecolor": GRID, "grid.color": GRID, "grid.linewidth": 0.6, "font.size": 11})
    return ok


def render(path, series, today: date, ratio, now_mw, plan_mw, base_pp, next90, reach, top_rows, n) -> None:
    import os
    ko = _font()
    L = (lambda k, e: k) if ko else (lambda k, e: e)  # noqa: E731
    fig = plt.figure(figsize=(10.8, 12.4), dpi=100)
    H = fig.get_figheight()
    fig.text(0.035, 1 - 0.25 / H, L("미국 AI 데이터센터, 계획 전력 중 얼마나 켜졌나", "US AI data centers: share of planned IT power online"),
             fontsize=20, weight="bold", va="top")
    fig.text(0.035, 1 - 0.66 / H, L(f"2026~2030년 최대 IT 전력 도달 예정 미국 AI 데이터센터 {n}곳 · 가동 IT 전력 ÷ 계획 IT 전력(전력 가중)",
                                    f"{n} US AI data centers reaching full IT power in 2026-2030 · online / planned IT power (power-weighted)"),
             fontsize=11, color=INK2, va="top")
    kp = [(f"{ratio:.1f}%", L("가동률(전력 가중)", "online share")), (f"{now_mw:,.0f} MW", L("현재 가동 IT 전력", "IT power online")),
          (f"{plan_mw:,.0f} MW", L("계획 IT 전력 합계", "planned IT power")), (f"{base_pp:+.1f}%p", L("2026-01-01 대비", "vs 2026-01-01")),
          (f"+{next90:,.0f} MW", L("다음 90일 가동 예정", "due in next 90 days"))]
    for i, (v, lab) in enumerate(kp):
        x = 0.035 + i * 0.19
        fig.text(x, 1 - 1.05 / H, v, fontsize=26 if i == 0 else 17, weight="bold", color=BLUE if i == 0 else INK, va="top")
        fig.text(x, 1 - 1.62 / H, lab, fontsize=10, color=MUTED, va="top")

    ax = fig.add_axes([0.08, 0.40, 0.88, 0.42])
    xs = [d for d, _ in series]
    ys = [v for _, v in series]
    past = [(d, v) for d, v in series if d <= today]
    now_v = past[-1][1] if past else 0.0
    past.append((today, now_v))
    fut = [(today, now_v)] + [(d, v) for d, v in series if d > today]
    ax.plot([d for d, _ in past], [v for _, v in past], color=BLUE, lw=2.6, drawstyle="steps-post",
            label=L("실측 추정(위성·공시, Epoch AI)", "estimated online (satellite & filings, Epoch AI)"))
    ax.plot([d for d, _ in fut], [v for _, v in fut], color=PLAN, lw=1.8, ls=(0, (4, 3)), drawstyle="steps-post",
            label=L("계획 일정대로 진행 시", "if built on schedule"))
    ax.axvline(today, color=ORANGE, lw=1.2, ls=":")
    ax.annotate(f"{ratio:.1f}% · {today:%m/%d}", (today, ratio), xytext=(-118, 14), textcoords="offset points",
                color=ORANGE, fontsize=12, weight="bold")
    for lv in ("50", "75"):
        v = reach.get(lv)
        if v and v != "도달":
            d = date(int(v[:4]), int(v[5:7]), 1)
            ax.annotate(L(f"{lv}% 도달 예정 {v}", f"{lv}% by {v}"), (d, float(lv)), xytext=(6, -16), textcoords="offset points",
                        color=MUTED, fontsize=9.5)
    ax.set_ylim(0, 105)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_yticklabels([f"{v}%" for v in (0, 25, 50, 75, 100)])
    ax.set_xlim(xs[0], max(xs[-1], today + timedelta(days=30)))
    ax.grid(axis="y")
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.legend(loc="lower right", frameon=False, fontsize=10, labelcolor=INK2)

    bx = fig.add_axes([0.30, 0.06, 0.62, 0.25])
    rows = list(reversed(top_rows))
    y = list(range(len(rows)))
    plan = [r["plan_mw"] for r in rows]
    cur = [r["now_mw"] for r in rows]
    bx.barh(y, plan, color=TRACK, height=0.62)
    bx.barh(y, cur, color=BLUE, height=0.62)
    top = max(plan) if plan else 1
    for i, r in enumerate(rows):
        bx.text(r["plan_mw"] + top * 0.01, i, f"{r['now_mw']:,.0f} / {r['plan_mw']:,.0f} MW ({r['pct']:.0f}%) · "
                + L(f"완공 {r['full'][:7]}", f"full {r['full'][:7]}"), va="center", fontsize=9.5, color=INK2)
    bx.set_yticks(y)
    bx.set_yticklabels([f"{r['name']}  ({r['owner']})" for r in rows], fontsize=10, color=INK)
    bx.set_xlim(0, top * 1.75)
    bx.set_xticks([])
    for s in ("top", "right", "bottom", "left"):
        bx.spines[s].set_visible(False)
    fig.text(0.035, 0.335, L("계획 전력 상위 6곳 — 가동(파랑) / 계획(남색)", "Top 6 by planned power — online (blue) / planned (navy)"),
             fontsize=13, weight="bold")
    fig.text(0.035, 0.012, L(f"데이터 Epoch AI Frontier Data Centers(CC BY 4.0) · 계단식 = 최근 값 유지 · 기준일 {today:%Y-%m-%d}",
                             f"Data: Epoch AI Frontier Data Centers (CC BY 4.0) · step = latest value carried · as of {today:%Y-%m-%d}"),
             fontsize=9, color=MUTED)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
