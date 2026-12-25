"""전략채널 브리프 그림 (1080x1280, 어두운 배경 — 같은 봇의 다른 차트와 같은 팔레트).

텔레그램 말풍선에서는 원본의 1/3 크기로 보인다. 그래서 글자는 30px 아래로 쓰지 않고,
설명 문장 대신 위치와 길이로 읽히게 한다: 국면은 눈금 위 점, 단계는 기준선을 넘었는지, 종목은 막대.
"""

from __future__ import annotations

from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager as fm  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle  # noqa: E402

W, H, LEFT, RIGHT = 1080, 1280, 60, 1020
SURF, INK, INK2, MUTED, TRACK = "#1a1a19", "#f0efec", "#c3c2b7", "#8f8e86", "#33332f"
BLUE, ZONE, STEEL, GRAY, ORANGE = "#3987e5", "#2c3e55", "#7f9cc0", "#77766f", "#d28e05"
AXES = {"narrative": "서사", "realization": "실현", "price": "가격"}


def korean_font() -> bool:
    for f in fm.findSystemFonts():
        if "NotoSansCJK-Regular" in f or "NotoSansCJK-Bold" in f:
            fm.fontManager.addfont(f)
    have = {f.name for f in fm.fontManager.ttflist}
    names = [n for n in ("Noto Sans CJK KR", "Noto Sans CJK JP") if n in have]
    plt.rcParams.update({"font.family": names + ["DejaVu Sans"], "axes.unicode_minus": False})
    return bool(names)


def render(path, report: dict, rows: list[dict]) -> None:
    """rows: [{axis, name, value, goal, ratio, passed, changed}] — ratio 는 기준 대비 달성도(1.0 = 기준)."""
    if not korean_font():
        raise RuntimeError("한글 글꼴 없음")
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100, facecolor=SURF)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W); ax.set_ylim(H, 0); ax.axis("off")

    def text(x, y, s, size, color=INK, bold=False, ha="left"):
        return ax.text(x, y, s, fontsize=size * 0.72, color=color, weight="bold" if bold else "normal", ha=ha, va="center")

    def left_edge(t):
        return t.get_window_extent(fig.canvas.get_renderer()).x0

    def bar(x, y, w, h, color, r=8):
        if w > 2 * r:                                  # 시작 쪽은 각지게, 값 쪽 끝만 둥글게
            ax.add_patch(FancyBboxPatch((x + r, y + r), w - 2 * r, h - 2 * r, boxstyle=f"round,pad={r},rounding_size={r}", fc=color, lw=0))
            ax.add_patch(Rectangle((x, y), 2 * r, h, fc=color, lw=0))
        elif w > 0:
            ax.add_patch(Rectangle((x, y), w, h, fc=color, lw=0))

    summary, last = report["summary"], report.get("last") or {}
    day = datetime.strptime(report["date"], "%Y-%m-%d")

    # 국면 ------------------------------------------------------------------
    text(LEFT, 62, "로봇 사이클", 40, INK2)
    text(RIGHT, 62, "%d/%d(%s)" % (day.month, day.day, "월화수목금토일"[day.weekday()]), 36, MUTED, ha="right")
    text(LEFT, 168, report["regime_name"], 124, bold=True)
    text(LEFT, 268, report["regime_short"], 44, INK2)

    gx = lambda g: LEFT + 24 + (max(-1.0, min(1.0, g)) + 1) / 2 * (RIGHT - LEFT - 48)      # 양 끝의 점도 눈금 안에
    top, tall = 388, 34
    for code, a, b, label in (("REALIZATION_LED", LEFT, gx(-0.3), "실현 선행"), ("BALANCED", gx(-0.3), gx(0.6), "균형"),
                              ("NARRATIVE_LED", gx(0.6), RIGHT, "서사 선행")):
        on = summary["regime"] == code
        ax.add_patch(Rectangle((a + 2, top), b - a - 4, tall, fc=ZONE if on else TRACK, lw=0))
        text((a + b) / 2, top + tall + 36, label, 34, INK if on else MUTED, bold=on, ha="center")
    now, prev, mid = gx(summary["gap"]), last.get("gap"), top + tall / 2
    if prev is not None and abs(gx(prev) - now) > 60:
        old = gx(prev)
        side = 1 if old > now else -1
        ax.annotate("", (now + side * 34, mid), (old - side * 24, mid), arrowprops={"arrowstyle": "-|>", "color": INK2, "lw": 3, "mutation_scale": 26})
        ax.add_patch(Circle((old, mid), 17, fc=SURF, ec=INK2, lw=3))
        if abs(old - now) > 110:
            text(min(max(old, LEFT + 46), RIGHT - 46), top - 32, "%d/%d" % (int(last["date"][5:7]), int(last["date"][8:10])), 32, MUTED, ha="center")
    ax.add_patch(Circle((now, mid), 28, fc=SURF, lw=0))
    ax.add_patch(Circle((now, mid), 22, fc=INK, lw=0))
    text(now, top - 32, "지금", 34, INK, bold=True, ha="center")

    # 단계 ------------------------------------------------------------------
    y0, step, bx, bw = 628, 62, 378, 372
    goal_x = bx + bw / 2
    text(LEFT, 556, "%d단계 중 %d단계 통과" % (len(rows), sum(r["passed"] for r in rows)), 46, bold=True)
    text(goal_x, 556 + 6, "기준", 32, INK2, ha="center")
    if any(r["changed"] for r in rows):
        key = text(RIGHT, 562, "지난번과 달라짐", 32, MUTED, ha="right")
        ax.add_patch(Circle((left_edge(key) - 22, 562), 9, fc=ORANGE, lw=0))
    seen = None
    for i, r in enumerate(rows):
        y = y0 + i * step
        if r["axis"] != seen:
            if seen is not None:
                ax.plot([LEFT, RIGHT], [y - step / 2] * 2, color=TRACK, lw=1.5)
            text(LEFT, y, AXES.get(r["axis"], ""), 32, MUTED)
            seen = r["axis"]
        if r["changed"]:
            ax.add_patch(Circle((LEFT + 80, y), 9, fc=ORANGE, lw=0))
        text(LEFT + 102, y, r["name"], 39, INK)
        ax.add_patch(Rectangle((bx, y - 13), bw, 26, fc=TRACK, lw=0))
        ratio = r["ratio"]
        if ratio is not None and ratio > 0:
            bar(bx, y - 13, min(ratio, 2.0) / 2 * bw, 26, BLUE if r["passed"] else GRAY)
            if ratio > 2:                              # 기준의 2배에서 자른 막대라는 표시
                for dx in (34, 48):
                    ax.plot([bx + bw - dx, bx + bw - dx + 12], [y + 15, y - 15], color=SURF, lw=4, solid_capstyle="butt")
        goal = text(RIGHT, y + 2, " / " + r["goal"] if r["goal"] else "", 31, MUTED, ha="right")
        edge, size = left_edge(goal) if r["goal"] else RIGHT, 39
        value = text(edge, y, r["value"], size, INK, bold=True, ha="right")
        while left_edge(value) < bx + bw + 8 and size > 26:      # −2,596%p 처럼 긴 값은 막대에 닿지 않게 줄인다
            size -= 1
            value.set_fontsize(size * 0.72)
    ax.plot([goal_x] * 2, [y0 - 34, y0 + (len(rows) - 1) * step + 28], color=INK2, lw=2.4, ls=(0, (5, 3)), zorder=5)

    # 종목 ------------------------------------------------------------------
    wl = report.get("watchlist") or {}
    if wl.get("stocks"):
        text(LEFT, 1036, "흐름 적합도 상위", 46, bold=True)
    hold = [r.get("ticker", "?") for r in wl.get("pending") or []]
    if hold:
        text(RIGHT, 1040, "보류 " + ", ".join(hold[:3]), 32, MUTED, ha="right")
    for i, r in enumerate((wl.get("stocks") or [])[:6]):
        x, y = LEFT + (i // 3) * 500, 1102 + (i % 3) * 58
        text(x, y, r["ticker"], 38, INK)
        ax.add_patch(Rectangle((x + 122, y - 11), 258, 22, fc=TRACK, lw=0))
        bar(x + 122, y - 11, 2.58 * r["score"], 22, STEEL)
        text(x + 460, y, "%.0f" % r["score"], 38, INK, bold=True, ha="right")

    fig.savefig(path, facecolor=SURF)
    plt.close(fig)
