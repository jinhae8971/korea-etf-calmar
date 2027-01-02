# -*- coding: utf-8 -*-
"""Brief Hub 시각화 계층 (2027-01-02 영길님: "전략채널은 시각화를 적극적으로, 텍스트는 한눈에 안 들어와").

글 위주 브리프를 카드 그림 한 장 + 짧은 캡션으로 바꾼다. 수집기는 건드리지 않고 각 latest.json(+history.json)만 읽는다.
  build(src_id, d, root) -> {"photos": [레포 상대 경로], "caption": 짧은 HTML} | None (어댑터 없음)
  pages(root)            -> docs/hub/index.html(주제별 대시보드 모음) + 대시보드가 없던 주제의 페이지
카드는 docs/cards/<id>.png. 색은 회색(정상)·옅은 주황(주의)·주황(경계), 강조는 남색 — 꼭 필요한 곳에만.
로컬 확인:  python brief_hub/viz.py            (모든 어댑터를 현재 데이터로 렌더)
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import textwrap

NAVY, ORANGE, AMBER, GREY, INK, LINE = "#1D2B4F", "#E8590C", "#F2B38A", "#8A94A6", "#1b2233", "#dfe3ea"
LV = {0: GREY, 1: AMBER, 2: ORANGE}
PAGES = "https://jinhae8971.github.io/korea-etf-calmar/"
WD = "월화수목금토일"
_plt = None


def plt():
    """matplotlib + 한글 글꼴을 필요할 때만 준비한다(허브는 보낼 것이 없는 실행이 대부분)."""
    global _plt
    if _plt:
        return _plt
    try:
        import matplotlib
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "matplotlib"], check=True)
        import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as p
    from matplotlib import font_manager as fm

    def find():
        return [f for f in fm.findSystemFonts() if "NotoSansCJK-Regular" in f or "NotoSansKR" in f or "NanumGothic." in f]
    fs = find()
    if not fs and sys.platform.startswith("linux"):
        subprocess.run("sudo apt-get update -q >/dev/null 2>&1; sudo apt-get install -y -q fonts-noto-cjk >/dev/null 2>&1", shell=True)
        fs = find()
    if not fs:
        raise RuntimeError("한글 글꼴 없음")
    fm.fontManager.addfont(fs[0])
    p.rcParams["font.family"] = fm.FontProperties(fname=fs[0]).get_name()
    p.rcParams["axes.unicode_minus"] = False
    _plt = p
    return p


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def num(x, d=0):
    return "n/a" if x is None else f"{x:,.{d}f}"


def sg(x, d=1, unit="%"):
    return "n/a" if x is None else f"{x:+.{d}f}{unit}"


def day_label(s):
    try:
        t = dt.date.fromisoformat(str(s)[:10])
        return f"{t.month}/{t.day}({WD[t.weekday()]})"
    except ValueError:
        return str(s)


def clean(s):
    """이모지·장식 기호를 뺀 한 줄."""
    s = re.sub(r"<[^>]+>", "", str(s))
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]", "", s)
    return re.sub(r"\s+", " ", s).strip(" ·")


def wrap(s, n):
    return "\n".join(textwrap.wrap(str(s), n)) if s else ""


def canvas(title, sub, w=8, h=6):
    p = plt()
    fig = p.figure(figsize=(w, h), dpi=150)
    fig.patch.set_facecolor("white")
    fig.text(0.035, 1 - 0.30 / h, title, fontsize=14, weight="bold", color=INK, va="top")
    fig.text(0.965, 1 - 0.34 / h, sub, fontsize=9, color="#667", va="top", ha="right")
    return fig


def save(fig, root, sid):
    out = os.path.join(root, "docs", "cards")
    os.makedirs(out, exist_ok=True)
    rel = f"docs/cards/{sid}.png"
    fig.savefig(os.path.join(root, rel), facecolor="white")
    plt().close(fig)
    return rel


def bare(ax):
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)


def tile(fig, rect, label, value, note, level, series=None, ref=None, wn=27):
    """지표 한 칸: 왼쪽 색 띠(수준) + 이름 + 큰 값 + 설명 + 추이선."""
    x, y, w, h = rect
    ax = fig.add_axes(rect); bare(ax)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.add_patch(plt().Rectangle((0, 0), 1, 1, color="#f6f7f9", lw=0))
    ax.add_patch(plt().Rectangle((0, 0), 0.022, 1, color=LV.get(level, GREY), lw=0))
    ax.text(0.06, 0.86, label, fontsize=9.5, color="#556", va="center")
    ax.text(0.06, 0.60, value, fontsize=15 if len(str(value)) <= 11 else 12, weight="bold", color=ORANGE if level == 2 else INK, va="center")
    ax.text(0.06, 0.40, wrap(note, wn), fontsize=8, color="#556", va="top", linespacing=1.35)
    if series and len(series) >= 3:
        sx = fig.add_axes([x + w * 0.60, y + h * 0.52, w * 0.36, h * 0.38]); bare(sx)
        sx.patch.set_alpha(0)
        sx.plot(range(len(series)), series, color=NAVY, lw=1.5)
        sx.scatter([len(series) - 1], [series[-1]], color=ORANGE if level == 2 else NAVY, s=16, zorder=3)
        if ref is not None:
            sx.axhline(ref, color=GREY, lw=0.7, ls="--")
        lo, hi = min(series), max(series)
        sx.set_ylim(lo - (hi - lo) * 0.15 - 1e-9, hi + (hi - lo) * 0.15 + 1e-9)
        fig.text(x + w * 0.96, y + h * 0.46, f"{len(series)}일 추이", fontsize=6.8, color="#889", ha="right", va="top")


def score_bar(fig, rect, score, mx, label, good_low=True):
    """단계 막대: 채워진 칸 수 = 점수."""
    ax = fig.add_axes(rect); bare(ax)
    ax.set_xlim(0, mx); ax.set_ylim(0, 1)
    hot = score / mx if mx else 0
    col = (ORANGE if hot >= 0.5 else AMBER if hot >= 0.25 else GREY) if good_low else (NAVY if hot >= 0.5 else AMBER if hot >= 0.25 else ORANGE)
    for i in range(mx):
        ax.add_patch(plt().Rectangle((i + 0.06, 0.1), 0.88, 0.8, color=col if i < score else "#e9ecf1", lw=0))
    fig.text(rect[0], rect[1] + rect[3] + 0.012, label, fontsize=10.5, weight="bold", color=INK, va="bottom")


def hist_series(root, rel, key, n=60):
    h = load(os.path.join(root, rel)) or []
    out = []
    for e in h[-n:]:
        for s in e.get("signals", []):
            if s.get("key") == key and isinstance(s.get("value"), (int, float)):
                out.append(s["value"])
    return out


# ───────────────────────── 어댑터 ─────────────────────────
def kospi_levels(d, root):
    p = plt()
    px = d["price"]
    res = sorted(d.get("resistances") or [], key=lambda r: r[1])
    sup = sorted(d.get("supports") or [], key=lambda r: -r[1])
    bull, bear = d.get("key_res"), d.get("swing_low")
    fig = canvas("KOSPI 매매기준점", f"{day_label(d.get('close_date'))} 종가 · 레벨은 주봉", 8, 7.4)
    ax = fig.add_axes([0.10, 0.07, 0.56, 0.80])
    lo = min([s[1] for s in sup] + [d.get("deep_target") or px]) * 0.96
    hi = max((bull or px) * 1.04, px * 1.12)
    ax.set_ylim(lo, hi); ax.set_xlim(0, 1); ax.set_xticks([])
    for s in ("top", "right", "bottom"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", labelsize=8.5, colors="#667")
    if bear:
        ax.axhspan(lo, bear, color=ORANGE, alpha=0.08, lw=0)
        ax.text(0.02, (lo + bear) / 2, "약세 시나리오 구간", fontsize=8.5, color=ORANGE, va="center")
    if bull:
        ax.axhspan(bull, hi, color=NAVY, alpha=0.08, lw=0)
        ax.text(0.02, (bull + hi) / 2, "강세 시나리오 구간", fontsize=8.5, color=NAVY, va="center")
    far, prev = [], None
    for name, v in sorted(res + sup, key=lambda r: -r[1]):
        if not lo < v < hi:
            far.append((name, v)); continue
        ax.axhline(v, color=NAVY if v > px else "#667", lw=1.0, ls="--" if "라운드" in name else "-")
        below = prev is not None and (prev - v) / (hi - lo) < 0.035        # 바로 위 레벨과 붙으면 선 아래에 적는다
        ax.text(0.99, v, f"{num(v)}  {name} ({sg((v / px - 1) * 100)})", fontsize=8.5, color=INK, ha="right", va="top" if below else "bottom")
        prev = v
    ax.axhline(px, color=ORANGE, lw=2.4)
    ax.text(0.02, px, f"현재 {num(px)} ({sg(d.get('chg_pct'), 2)})", fontsize=10.5, weight="bold", color=ORANGE, va="bottom")
    if d.get("ma") and lo < d["ma"] < hi:
        ax.axhline(d["ma"], color=GREY, lw=0.9, ls=":")
        ax.text(0.02, d["ma"], f"20주선 {num(d['ma'])}", fontsize=8, color="#667", va="bottom", ha="left")
    # 오른쪽: 상태 요약
    rx = 0.70
    fig.text(rx, 0.855, "국면", fontsize=9, color="#667")
    fig.text(rx, 0.82, wrap(d.get("regime", ""), 12), fontsize=12, weight="bold", color=ORANGE, va="top", linespacing=1.3)
    rows = [("RSI(14)", num(d.get("rsi"), 1), (d.get("rsi") or 50) < 30 or (d.get("rsi") or 50) > 70),
            ("MACD", f"{d.get('macd_state', '')} · 히스토 {d.get('hist_state', '')}", d.get("macd_state") == "역배열"),
            ("슈퍼트렌드", f"{num(d.get('st'))} ({'상승' if d.get('st_up') else '하락'})", not d.get("st_up")),
            ("20주선 이격", sg(((px / d['ma']) - 1) * 100) if d.get("ma") else "n/a", False),
            ("ATR(주)", num(d.get("atr")), False)]
    y = 0.70
    for k, v, warn in rows:
        fig.text(rx, y, k, fontsize=8.5, color="#667")
        fig.text(rx, y - 0.028, wrap(v, 15), fontsize=10.5, weight="bold", color=ORANGE if warn else INK, va="top", linespacing=1.25)
        y -= 0.092
    if far:
        fig.text(rx, y, "범위 밖 레벨", fontsize=8.5, color="#667")
        fig.text(rx, y - 0.028, "\n".join(f"{num(v)} {n} ({sg((v / px - 1) * 100, 0)})" for n, v in far[:4]), fontsize=8.5, color=INK, va="top", linespacing=1.5)
    card = save(fig, root, "kospi_levels")
    sc = d.get("scenarios") or {}
    up = next((r for r in res if r[1] > px), None)
    dn = next((s for s in sup if s[1] < px), None)
    cap = [f"<b>KOSPI 매매기준점</b> {day_label(d.get('close_date'))} 종가",
           f"{num(px)} ({sg(d.get('chg_pct'), 2)}) · {html.escape(d.get('regime', ''))}"]
    if up and dn:
        cap.append(f"위 저항 {num(up[1])} ({sg((up[1] / px - 1) * 100)}) / 아래 지지 {num(dn[1])} ({sg((dn[1] / px - 1) * 100)})")
    for k, lab in (("bull", "강세 전환"), ("bear", "약세 확대")):
        if sc.get(k, {}).get("trigger"):
            cap.append(f"{lab}: {html.escape(sc[k]['trigger'])}")
    cap.append(f'<a href="{PAGES}kospi-levels/">대시보드(시나리오 전문)</a> · 참고용 분석')
    return {"photos": [card], "caption": "\n".join(cap)}


def _wave(d, root, sid, title, sub, page, note):
    p = plt()
    imp, abc = d.get("impulse") or {}, d.get("abc") or {}
    pts = [(k, imp[k]) for k in "012345" if k in imp] + [(k, abc[k]) for k in "ABC" if k in abc]
    fig = canvas(title, f"{day_label(d.get('close_date'))} {sub}", 8, 7.6)
    ax = fig.add_axes([0.09, 0.40, 0.86, 0.48])
    xs = [dt.date.fromisoformat(v["date"]) for _, v in pts]
    ys = [v["p"] for _, v in pts]
    ax.plot(xs, ys, color=NAVY, lw=2, marker="o", ms=4)
    for (k, v), x in zip(pts, xs):
        up = k in "135B"
        ax.annotate(f"{k}\n{num(v['p'])}" if up else f"{num(v['p'])}\n{k}", (x, v["p"]), xytext=(0, 7 if up else -7), textcoords="offset points",
                    ha="center", va="bottom" if up else "top", fontsize=8.5, color=INK, weight="bold", linespacing=1.1)
    today = dt.date.fromisoformat(d["close_date"])
    ax.plot([xs[-1], today], [ys[-1], d["price"]], color=ORANGE, lw=2)
    ax.scatter([today], [d["price"]], color=ORANGE, s=40, zorder=4)
    ax.annotate(f"현재 {num(d['price'])}", (today, d["price"]), xytext=(6, 4), textcoords="offset points", fontsize=9, color=ORANGE, weight="bold")
    x0, x1 = xs[0], today + dt.timedelta(days=120)
    for lab, v, c in [("되돌림 61.8%", (d.get("fib") or {}).get("0.618"), GREY), ("C=A×0.618", (d.get("c_targets") or {}).get("0.618"), GREY),
                      ("EMA50", d.get("ema50"), NAVY), ("EMA200", d.get("ema200"), NAVY)]:
        if v:
            ax.axhline(v, color=c, lw=0.8, ls="--" if c == GREY else ":")
            ax.text(x0 + dt.timedelta(days=40), v, f"{lab} {num(v)}", fontsize=7.8, color="#556", ha="left", va="bottom")
    ax.set_xlim(x0 - dt.timedelta(days=15), x1)
    ax.set_ylim(min(ys) * 0.45, max(ys) * 1.10)
    ax.tick_params(labelsize=8, colors="#667")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(True, color="#eef0f4", lw=0.6)
    # 아래: C파 완성도
    items = d.get("score_items") or []
    fig.text(0.09, 0.325, f"C파 완성도 {d.get('score')}/100", fontsize=12, weight="bold", color=INK)
    fig.text(0.40, 0.327, d.get("phase_label", ""), fontsize=9.5, color=ORANGE)
    bx = fig.add_axes([0.40, 0.035, 0.55, 0.27]); bare(bx)
    bx.set_xlim(0, 1); bx.set_ylim(len(items), 0)
    for i, it in enumerate(items):
        r = it["pts"] / it["max"] if it["max"] else 0
        col = NAVY if r >= 0.8 else AMBER if r >= 0.3 else ORANGE
        bx.add_patch(p.Rectangle((0, i + 0.2), 0.16, 0.6, color="#e9ecf1", lw=0))
        bx.add_patch(p.Rectangle((0, i + 0.2), 0.16 * r, 0.6, color=col, lw=0))
        bx.text(0.18, i + 0.5, f"{it['pts']:.0f}/{it['max']}", fontsize=7.8, color="#556", va="center")
        bx.text(0.27, i + 0.5, clean(it["text"]), fontsize=8, color=INK, va="center")
    gx = fig.add_axes([0.09, 0.035, 0.27, 0.27]); bare(gx)
    gx.set_xlim(0, 1); gx.set_ylim(len(items), 0)
    groups, last = [], None
    for i, it in enumerate(items):
        if it["group"] != last:
            groups.append([it["group"], i, 0, 0]); last = it["group"]
        groups[-1][2] += it["pts"]; groups[-1][3] += it["max"]
    for g, i, pts_, mx in groups:
        gx.text(0, i + 0.5, g, fontsize=9, weight="bold", color=INK, va="center")
        gx.text(0.98, i + 0.5, f"{pts_:.0f}/{mx}", fontsize=9, color="#556", va="center", ha="right")
    card = save(fig, root, sid)
    cap = [f"<b>{title}</b> {day_label(d.get('close_date'))} {sub.split(' · ')[0]}",
           f"{num(d['price'])} ({sg(d.get('chg_pct'), 2)}) · {html.escape(d.get('phase_label', ''))}",
           f"C파 완성도 {d.get('score')}/100"]
    if d.get("ema50"):
        cap.append(f"C 종료 확인: 주봉 종가 EMA50 {num(d['ema50'])} 회복")
    if abc.get("B"):
        cap.append(f"조정 종료 확정: B 고점 {num(abc['B']['p'])} 돌파")
    cap.append(f'<a href="{PAGES}{page}">대시보드({note})</a> · 파동 카운트는 참고용')
    photos = [card] + [ph for ph in (d.get("photos") or []) if os.path.exists(os.path.join(root, ph))]
    return {"photos": photos, "caption": "\n".join(cap)}


def kospi_wave(d, root):
    return _wave(d, root, "kospi_wave", "KOSPI 엘리어트 파동", "종가 · 주봉 · 5파 상승 → ABC 조정", "kospi-wave/", "유사 사례·전문")


def btc_wave(d, root):
    """코스피 파동과 같은 카드 + 지난 사이클(고점 이후 경로) 비교 카드."""
    out = _wave(d, root, "btc_wave", "BTC 엘리어트 파동", "UTC 종가 · 주봉 · 5파 상승 → ABC 조정", "btc-wave/", "지난 사이클·전문")
    cy = d.get("cycles") or {}
    if cy.get("past") and cy.get("cur_path"):
        fig = canvas("BTC 고점 이후 경로와 지난 사이클", f"주봉 종가 · 고점 = 100 · 현재 {cy['weeks_since']}주차", 8, 5.6)
        ax = fig.add_axes([0.09, 0.10, 0.86, 0.74])
        for c, ls in zip(cy["past"], ("-", "--", ":")):
            ax.plot(range(len(c["path"])), c["path"], color=GREY, lw=1.5, ls=ls, label=f"{c['label']} 고점 (바닥 {c['weeks_to_low']}주 · {c['dd_low']:+.0f}%)")
            lo = min(range(len(c["path"])), key=lambda i: c["path"][i] if i <= 80 else 1e9)
            ax.scatter([lo], [c["path"][lo]], color=GREY, s=22, zorder=3)
        cur = cy["cur_path"]
        ax.plot(range(len(cur)), cur, color=NAVY, lw=2.6, label=f"이번 (고점 {cy.get('cur_peak_date', '')[:7]})")
        ax.scatter([len(cur) - 1], [cur[-1]], color=ORANGE, s=46, zorder=5)
        ax.annotate(f"현재 {cur[-1]:.0f}\n({cy['dd_now']:+.0f}%)", (len(cur) - 1, cur[-1]), xytext=(8, 6), textcoords="offset points", fontsize=9.5, color=ORANGE, weight="bold")
        if cy.get("weeks_to_low_range"):
            w0, w1 = cy["weeks_to_low_range"]
            ax.axvspan(w0, w1, color=NAVY, alpha=0.07, lw=0)
            ax.text((w0 + w1) / 2, 96, f"지난 3회 바닥\n{w0}~{w1}주", fontsize=8.5, color=NAVY, ha="center", va="top")
        ax.set_yscale("log")
        ticks = [10, 15, 20, 30, 40, 60, 80, 100]
        ax.set_yticks(ticks); ax.set_yticklabels([str(t) for t in ticks]); ax.minorticks_off()
        ax.set_ylim(min(12, min(min(c["path"]) for c in cy["past"]) * 0.9), 108); ax.set_xlim(0, 110)
        ax.set_xlabel("고점 이후 주", fontsize=9, color="#556")
        ax.tick_params(labelsize=8, colors="#667")
        ax.legend(fontsize=8.5, frameon=False, loc="upper right")
        ax.grid(True, color="#eef0f4", lw=0.6)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        fig.text(0.965, 0.012, "지난 사이클은 관측 기록이며 이번 사이클의 예측이 아님", fontsize=7.3, color="#889", ha="right")
        os.makedirs(os.path.join(root, "docs", "cards"), exist_ok=True)
        fig.savefig(os.path.join(root, "docs/cards/btc_wave_cycles.png"), facecolor="white"); plt().close(fig)
        out["photos"].append("docs/cards/btc_wave_cycles.png")
        cap = out["caption"].split("\n")
        cap.insert(-1, f"고점 후 {cy['weeks_since']}주차 · 고점 대비 {cy['dd_now']:+.0f}% (지난 3회 바닥 {cy['weeks_to_low_range'][0]}~{cy['weeks_to_low_range'][1]}주 · {cy['dd_low_range'][0]:+.0f}~{cy['dd_low_range'][1]:+.0f}%)")
        out["caption"] = "\n".join(cap)
    return out


def _signals_card(d, root, sid, title, hist_rel, score_label, good_low, cols, refs=None, extra_tile=None):
    sig = d.get("signals") or []
    ph = d.get("phase") or {}
    n = len(sig) + (1 if extra_tile else 0)
    rows = (n + cols - 1) // cols
    H = 1.75 + rows * 1.55
    fig = canvas(title, f"{d.get('as_of_kst', d.get('as_of', ''))} KST", 8, H)
    score_bar(fig, [0.035, 1 - 1.25 / H, 0.93, 0.28 / H], ph.get("score", 0), ph.get("max", 1),
              f"국면: {ph.get('phase', '')}  ({score_label} {ph.get('score')}/{ph.get('max')})", good_low)
    tw, th = (0.93 - 0.02 * (cols - 1)) / cols, 1.40 / H
    tiles = [(s["label"], re.split(r"\s{2,}| · |\(", re.sub(r"<[^>]+>", "", str(s.get("display", ""))))[0].strip(), clean(s.get("note", "")), s.get("level", 0),
              hist_series(root, hist_rel, s["key"]), (refs or {}).get(s["key"])) for s in sig]
    if extra_tile:
        tiles.append(extra_tile)
    for i, t in enumerate(tiles):
        r, c = divmod(i, cols)
        tile(fig, [0.035 + c * (tw + 0.02), 1 - (1.62 + (r + 1) * 1.55 - 0.10) / H, tw, th], *t)
    return save(fig, root, sid), sig, ph


def topsignal(d, root):
    card, sig, ph = _signals_card(d, root, "topsignal", "크립토 고점신호", "topsignal/data/history.json", "과열도", True, 2)
    cap = [f"<b>크립토 고점신호</b> {d.get('as_of_kst', '')}", f"국면 {ph.get('phase')} · 과열도 {ph.get('score')}/{ph.get('max')}"]
    hot = [f"{s['label']} {clean(s.get('display', ''))}: {clean(s.get('note', ''))}" for s in sig if s.get("level", 0) > 0]
    cap += [f"- {html.escape(x)}" for x in hot] or ["주의 이상 지표 없음"]
    cap += [f"변화: {html.escape(clean(c if isinstance(c, str) else c.get('text', '')))}" for c in (d.get("changes") or [])[:3]]
    cap.append(f'<a href="{PAGES}top-signal/">대시보드</a> · 관측 리포트')
    return {"photos": [card], "caption": "\n".join(cap)}


def btc_macro(d, root):
    h = load(os.path.join(root, "btc_macro/data/history.json")) or []
    btc = [e["btc_price"] for e in h[-60:] if e.get("btc_price")]
    oc = d.get("onchain") or {}
    extra = ("BTC 가격 · 온체인 유동성", f"${num(d.get('btc_price'))}", f"온체인 {oc.get('label', 'n/a')} {oc.get('streak', '')}일째 · 스테이블 7일 {sg(oc.get('d7'), 2)}", 0, btc, None)
    card, sig, ph = _signals_card(d, root, "btc_macro", "BTC 매크로 레이더", "btc_macro/data/history.json", "순풍도", False, 2, extra_tile=extra)
    cap = [f"<b>BTC 매크로 레이더</b> {d.get('as_of_kst', '')}", f"국면 {ph.get('phase')} · 순풍도 {ph.get('score')}/{ph.get('max')}"]
    bad = [s["label"] for s in sig if s.get("level") == 2]
    mid = [s["label"] for s in sig if s.get("level") == 1]
    if bad:
        cap.append("역풍: " + html.escape(", ".join(bad)))
    if mid:
        cap.append("중립: " + html.escape(", ".join(mid)))
    ch = [clean(c if isinstance(c, str) else c.get("text", "")) for c in (d.get("changes") or [])[:3]]
    cap.append("변화: " + html.escape(" / ".join(ch)) if ch else "전일과 같은 국면")
    cap.append(f'<a href="{PAGES}btc-macro/">대시보드</a> · 관측 리포트')
    return {"photos": [card], "caption": "\n".join(cap)}


ST_KO = {"EXPAND": ("확장", NAVY), "NEUTRAL": ("중립", GREY), "SOFTEN": ("둔화", AMBER), "CONTRACT": ("수축", ORANGE), "CRITICAL": ("급수축", ORANGE)}


def onchain_liquidity(d, root):
    p = plt()
    m = d.get("metrics") or {}
    h = load(os.path.join(root, "onchain_liquidity/data/history.json")) or []
    h = h[-90:]
    st, col = ST_KO.get(d.get("state"), (d.get("state"), GREY))
    fig = canvas("온체인 유동성", f"{d.get('as_of', '')} UTC 종가 · 관측기", 8, 7.2)
    fig.text(0.035, 0.885, f"상태: {st}", fontsize=13, weight="bold", color=ORANGE if col == ORANGE else INK)
    fig.text(0.26, 0.887, f"연속 {d.get('streak', 1)}일 · 근거 {clean(' / '.join(d.get('reasons') or []))}", fontsize=9, color="#556")
    sx = fig.add_axes([0.035, 0.835, 0.93, 0.028]); bare(sx)
    sx.set_xlim(0, max(len(h), 1)); sx.set_ylim(0, 1)
    for i, e in enumerate(h):
        sx.add_patch(p.Rectangle((i, 0), 1, 1, color=ST_KO.get(e.get("state"), ("", "#e9ecf1"))[1], lw=0))
    fig.text(0.965, 0.828, f"최근 {len(h)}일 상태 (남색 확장 · 회색 중립 · 옅은 주황 둔화 · 주황 수축)", fontsize=7, color="#889", ha="right", va="top")
    s, t, x = m.get("stable") or {}, m.get("tvl") or {}, m.get("dex") or {}
    tiles = [("스테이블 총공급", f"${(s.get('level') or 0) / 1e9:.1f}B", f"7일 {sg(s.get('d7'), 2)} · 30일 {sg(s.get('d30'), 2)} · 순발행 7일 ${(s.get('net7') or 0) / 1e6:,.0f}M",
              2 if (s.get("d7") or 0) < -1 else 1 if (s.get("d7") or 0) < 0 else 0, [e["stable"] / 1e9 for e in h if e.get("stable")]),
             ("DeFi TVL (가격중립)", f"${(t.get('level') or 0) / 1e9:.1f}B", f"가격중립 7일 {sg(t.get('real7'), 1, '%p')} · 명목 7일 {sg(t.get('d7'))} · 30일 {sg(t.get('d30'))}",
              2 if (t.get("real7") or 0) < -3 else 1 if (t.get("real7") or 0) < -1 else 0, [e["tvl"] / 1e9 for e in h if e.get("tvl")]),
             ("DEX 거래대금", f"${(x.get('level') or 0) / 1e9:.2f}B", f"7일 평균 ${(x.get('avg7') or 0) / 1e9:.2f}B · 30일 z {sg(x.get('z'), 2, '')}",
              2 if (x.get("z") or 0) < -2 else 1 if (x.get("z") or 0) < -1 else 0, [e["dex"] / 1e9 for e in h if e.get("dex")])]
    for i, tl in enumerate(tiles):
        tile(fig, [0.035 + i * 0.3167, 0.555, 0.2967, 0.225], *tl)
    ch = sorted(m.get("chains") or [], key=lambda c: c.get("p7") or 0)
    ax = fig.add_axes([0.25, 0.05, 0.62, 0.43])
    ax.barh(range(len(ch)), [c["p7"] for c in ch], color=[NAVY if c["p7"] >= 0 else AMBER for c in ch], height=0.62)
    ax.set_yticks(range(len(ch))); ax.set_yticklabels([c["chain"] for c in ch], fontsize=8.8)
    ax.axvline(0, color="#333", lw=0.8)
    mx = max(abs(c["p7"]) for c in ch) if ch else 1
    ax.set_xlim(-mx * 1.75, mx * 1.75)
    for i, c in enumerate(ch):
        ax.text(c["p7"] + (mx * 0.04 if c["p7"] >= 0 else -mx * 0.04), i, f"{c['p7']:+.2f}% (${c['abs7'] / 1e6:+,.0f}M)", fontsize=8, va="center",
                ha="left" if c["p7"] >= 0 else "right", color=INK)
    ax.set_title("체인별 스테이블 7일 이동", fontsize=10, loc="left", color=INK)
    ax.tick_params(axis="x", labelsize=7.5, colors="#889")
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    card = save(fig, root, "onchain_liquidity")
    cap = [f"<b>온체인 유동성</b> {d.get('as_of', '')}", f"상태 {st} · 연속 {d.get('streak', 1)}일"]
    cap += [f"- {html.escape(clean(r))}" for r in (d.get("reasons") or [])[:3]]
    cap.append(f'<a href="{PAGES}onchain-liquidity/">대시보드</a> · 관측기이며 예측기가 아님')
    return {"photos": [card], "caption": "\n".join(cap)}


BR = {0: ("강세", NAVY), 1: ("베어", ORANGE), 2: ("반등 감시", AMBER), 3: ("베어랠리", ORANGE), 4: ("전환", NAVY)}


def bear_rally(d, root):
    p = plt()
    A = d.get("assets") or []
    fig = canvas("베어랠리 레이더", f"{day_label(d.get('hub_date') or d.get('as_of_date'))} · {clean(d.get('basis', ''))[:60]}", 8, 1.5 + 0.62 * len(A))
    ax = fig.add_axes([0.035, 0.04, 0.93, 1 - 1.0 / (1.5 + 0.62 * len(A))]); bare(ax)
    cols = [("자산", 0.0), ("상태", 0.13), ("고점 대비", 0.31), ("저점 대비 반등", 0.44), ("200일선", 0.60), ("RSI", 0.71), ("베어랠리 근거", 0.79), ("전환 근거", 0.90)]
    ax.set_xlim(0, 1); ax.set_ylim(len(A) + 0.1, -0.75)
    for c, x in cols:
        ax.text(x + 0.005, -0.32, c, fontsize=8.5, color="#667", weight="bold", va="center")
    for i, a in enumerate(A):
        name, col = BR.get(a.get("state"), (a.get("state_ko", ""), GREY))
        name = a.get("state_ko") or name
        ax.add_patch(p.Rectangle((0, i + 0.06), 1, 0.88, color="#f6f7f9", lw=0))
        ax.text(0.008, i + 0.5, a["key"], fontsize=11, weight="bold", color=INK, va="center")
        ax.add_patch(p.Rectangle((0.13, i + 0.2), 0.16, 0.6, color=col, lw=0))
        ax.text(0.21, i + 0.5, name, fontsize=9.5, weight="bold", color="white" if col in (NAVY, ORANGE) else INK, va="center", ha="center")
        dd = a.get("dd_peak")
        ax.text(0.315, i + 0.5, "n/a" if dd is None else f"{dd * 100:+.0f}%", fontsize=10, color=ORANGE if (dd or 0) <= -0.2 else INK, va="center")
        rp = a.get("rally_pct")
        ax.text(0.445, i + 0.5, "-" if rp is None else f"{rp * 100:+.1f}%", fontsize=10, color=INK, va="center")
        g = a.get("ma200_gap")
        ax.text(0.605, i + 0.5, "n/a" if g is None else f"{g * 100:+.1f}%", fontsize=10, color=ORANGE if (g or 0) < 0 else INK, va="center")
        ax.text(0.715, i + 0.5, num(a.get("rsi"), 0), fontsize=10, color=INK, va="center")
        for x0, got, mx, c in ((0.79, a.get("bear_hits") or 0, a.get("hits_max") or 0, ORANGE), (0.90, a.get("shift_score") or 0, a.get("shift_max") or 0, NAVY)):
            if a.get("state") in (0,) and c == ORANGE:
                ax.text(x0 + 0.005, i + 0.5, "-", fontsize=10, color="#889", va="center"); continue
            for k in range(mx):
                ax.add_patch(p.Rectangle((x0 + k * 0.0135, i + 0.32), 0.0105, 0.36, color=c if k < got else "#d9dde5", lw=0))
    card = save(fig, root, "bear_rally")
    msg = d.get("message") or ""
    mm = re.search(r"<b>오늘 바뀐 것</b>\n(.*?)(?:\n\n|$)", msg, re.S)
    changed = clean(mm.group(1).replace("\n", " / ")) if mm else ""
    cnt = {}
    for a in A:
        cnt[a.get("state_ko", "")] = cnt.get(a.get("state_ko", ""), []) + [a["key"]]
    cap = [f"<b>베어랠리 레이더</b> {day_label(d.get('hub_date') or d.get('as_of_date'))}", f"오늘 바뀐 것: {html.escape(changed or '없음')}"]
    cap += [f"{html.escape(k)}: {', '.join(v)}" for k, v in cnt.items()]
    for a in A:                                            # 판정이 임박한 자산의 조건 한 줄
        if a.get("state") == 2 and a.get("turn_level"):
            cap.append(f"- {a['key']}: {num(a['turn_level'], 0 if a['turn_level'] > 1000 else 2)} 아래 마감 시 판정 대상 · 저항 {html.escape(str(a.get('res_name', '')))} {num(a.get('res_level'), 0 if (a.get('res_level') or 0) > 1000 else 2)}")
    cap.append(f'<a href="{d.get("pages_url") or PAGES + "bear-rally/"}">대시보드(자산별 차트)</a>')
    photos = [card]
    ov = os.path.join("docs", "bear-rally", str(d.get("overview") or ""))
    if d.get("overview") and os.path.exists(os.path.join(root, ov)) and ("없음" not in (changed or "없음") or dt.date.fromisoformat(str(d.get("hub_date") or d.get("as_of_date"))[:10]).weekday() == 0):
        photos.append(ov)
    return {"photos": photos, "caption": "\n".join(cap)}


def hood_chainrev(d, root):
    rows = (d.get("rows") or [])[:10]
    anc = d.get("anchor") or {}
    deltas = d.get("deltas") or {}
    h = load(os.path.join(root, "hood_chainrev/data/history.json")) or []
    fig = canvas("체인 프로토콜 수익 순위", f"{d.get('as_of_date', '')} · DefiLlama Revenue 30일 · 온체인 {d.get('universe_size')}개 체인", 8, 7.4)
    ax = fig.add_axes([0.24, 0.36, 0.64, 0.50])
    y = range(len(rows))
    hot = [r.get("slug") == anc.get("slug") for r in rows]
    ax.barh(y, [r["rev30"] / 1e6 for r in rows], color=[ORANGE if x else NAVY for x in hot], height=0.66)
    ax.set_yticks(list(y))
    ax.set_yticklabels([f"{i + 1}. {r['name']}" for i, r in enumerate(rows)], fontsize=9)
    for lab, x in zip(ax.get_yticklabels(), hot):
        lab.set_color(ORANGE if x else INK); lab.set_weight("bold" if x else "normal")
    ax.invert_yaxis()
    mx = max(r["rev30"] for r in rows) / 1e6 if rows else 1
    for i, r in enumerate(rows):
        dl = deltas.get(r.get("slug"), 0)
        ax.text(r["rev30"] / 1e6 + mx * 0.015, i, f"${r['rev30'] / 1e6:,.1f}M" + (f"  순위 {'+' if dl > 0 else ''}{dl}" if dl else "") +
                (f"  24h {r['momentum']:.1f}배" if (r.get("momentum") or 1) >= 1.5 or (r.get("momentum") or 1) <= 0.5 else ""),
                fontsize=8.3, va="center", color=INK)
    ax.set_xlim(0, mx * 1.3); ax.tick_params(axis="x", labelsize=7.5, colors="#889")
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    share = [e["hood_share_30d"] * 100 for e in h[-90:] if e.get("hood_share_30d") is not None]
    rank = [(e.get("chains") or {}).get(anc.get("slug") or "robinhood", {}).get("rank30") for e in h[-90:]]
    rank = [r for r in rank if r]
    tile(fig, [0.035, 0.05, 0.455, 0.23], f"{anc.get('name', 'Robinhood Chain')} 30일 수익 (추이선은 점유율)", f"${(anc.get('rev30') or 0) / 1e6:.1f}M",
         f"온체인 점유율 {share[-1]:.2f}% · TVL당 연수익 {(anc.get('rpt') or 0) * 100:.1f}% · 24시간 일평균의 {anc.get('momentum') or 0:.1f}배" if share else "", 0, share)
    tile(fig, [0.51, 0.05, 0.455, 0.23], "30일 수익 순위", f"{rank[-1]}위" if rank else "n/a", "추이선은 위로 갈수록 순위 상승", 0, [-r for r in rank])
    card = save(fig, root, "hood_chainrev")
    cap = [f"<b>체인 프로토콜 수익 순위</b> {d.get('as_of_date', '')}",
           f"{html.escape(anc.get('name', 'Robinhood Chain'))} 30일 {rank[-1] if rank else '?'}위 · ${(anc.get('rev30') or 0) / 1e6:.1f}M"]
    cap += [f"- {html.escape(clean(e.get('text', '')))}" for e in (d.get("events") or [])[:4]] or ["변화 감지 없음"]
    cap.append(f'<a href="{PAGES}hood-chainrev/">대시보드(전체 순위·추이)</a> · 관측 리포트')
    return {"photos": [card], "caption": "\n".join(cap)}


def ai_credit(d, root):
    """AI 크레딧 레이더: 수집은 별도 레포(ai-credit-radar). 허브가 받아 둔 docs/data.json 으로 그린다."""
    p = plt()
    x = load(os.path.join(root, "ai_credit/data/data.json"))
    if not x or not x.get("entities"):
        raise RuntimeError("ai_credit data.json 없음")
    msg = d.get("message") or ""
    mm = re.search(r"<b>판단</b>\s*(.+)", msg)
    verdict = clean(mm.group(1)) if mm else ""
    fig = canvas("AI 크레딧 레이더", f"기준 {x.get('asof', '')} 종가 · 지수는 주가 기반 대리지표", 8, 8.4)
    fig.text(0.035, 0.905, f"판단: {verdict}" if verdict else "", fontsize=11.5, weight="bold", color=ORANGE if d.get("alert") else INK)
    band = lambda v: ("과열", 2) if v >= 75 else ("확대", 1) if v >= 60 else ("관망", 0) if v >= 40 else ("안정", 0)  # noqa: E731
    ents = x["entities"][:4]
    tw = (0.93 - 0.02 * 3) / 4
    for i, e in enumerate(ents):
        lab, lv = band(e.get("csi") or 0)
        ch = None if e.get("csi_prev") is None else e["csi"] - e["csi_prev"]
        cds = e.get("cds") or {}
        note = f"직전 대비 {sg(ch, 1, '')}" + (f" · CDS {num(cds.get('last'))}bp ({str(cds.get('last_date', ''))[5:].replace('-', '/')})" if cds.get("last") else "")
        tile(fig, [0.035 + i * (tw + 0.02), 0.70, tw, 0.175], e["name"] + ("*" if e.get("type") == "proxy" else ""), f"{e['csi']:.0f} {lab}", note, lv,
             [v for _, v in (e.get("csi_hist") or [])[-120:]], None, 13)
    fig.text(0.035, 0.885, "크레딧 스트레스 지수 (0~100, 75 이상 과열)", fontsize=9, color="#667")
    for i, m in enumerate((x.get("measured") or [])[:2]):
        ax = fig.add_axes([0.075 + i * 0.49, 0.345, 0.40, 0.27])
        ser = [(dt.date.fromisoformat(r[0]), r[1]) for r in (m.get("series") or [])]
        ax.plot([a for a, _ in ser], [b for _, b in ser], color=NAVY, lw=1.8, marker="o", ms=3.5)
        ax.scatter([ser[-1][0]], [ser[-1][1]], color=ORANGE, s=34, zorder=4)
        if m.get("alert_bp"):
            ax.axhline(m["alert_bp"], color=ORANGE, lw=1, ls="--")
            ax.text(ser[0][0], m["alert_bp"], f"경보선 {num(m['alert_bp'])}", fontsize=7.8, color=ORANGE, va="bottom")
        for b in (m.get("baselines") or []):
            if b.get("kind") == "ref":
                ax.axhline(b["bp"], color=GREY, lw=0.8, ls=":")
                ax.text(ser[0][0], b["bp"], f"{b['label']} {num(b['bp'])}", fontsize=7.3, color="#667", va="bottom")
        ax.set_title(f"{m['name']} 5Y CDS {num(m['last'])}bp ({sg(m.get('chg'), 0, '')}) · {str(m.get('last_date', ''))[5:].replace('-', '/')} 보도", fontsize=9.5, loc="left", color=INK)
        ax.tick_params(labelsize=7.5, colors="#667")
        import matplotlib.dates as mdates
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%y/%m")); ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        ax.grid(True, color="#eef0f4", lw=0.6)
    mac = x.get("macro") or {}
    if mac.get("series"):
        ax = fig.add_axes([0.075, 0.055, 0.89, 0.20])
        ms = [(dt.date.fromisoformat(a), b) for a, b in mac["series"]]
        ax.plot([a for a, _ in ms], [b for _, b in ms], color=NAVY, lw=1.6)
        ax.fill_between([a for a, _ in ms], [b for _, b in ms], min(b for _, b in ms) * 0.97, color=NAVY, alpha=0.06)
        ax.scatter([ms[-1][0]], [ms[-1][1]], color=ORANGE, s=30, zorder=4)
        ax.set_title(f"시장 전체: BBB 회사채 스프레드(OAS) {num(mac.get('bbb_oas_bp'))}bp · 2년 백분위 {(mac.get('percentile_2y') or 0) * 100:.0f}%", fontsize=9.5, loc="left", color=INK)
        ax.tick_params(labelsize=7.5, colors="#667")
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        ax.grid(True, color="#eef0f4", lw=0.6)
    fig.text(0.965, 0.012, "* 단일종목 CDS 없음: 보증·컴퓨트 제공자 크레딧 대리치 · 실측 CDS는 보도 기준 값", fontsize=7, color="#889", ha="right")
    card = save(fig, root, "ai_credit")
    cap = [f"<b>AI 크레딧 레이더</b> 기준 {x.get('asof', '')} 종가"]
    if verdict:
        cap.append(f"판단: {html.escape(verdict)}")
    ms_ = (x.get("measured") or [])[:2]
    if ms_:
        cap.append("실측 CDS: " + " · ".join(f"{m['name']} {num(m['last'])}bp (경보선까지 {num(m.get('to_alert'))}bp)" for m in ms_))
    hot = [e["name"] for e in ents if (e.get("csi") or 0) >= 75]
    cap.append("과열(75 이상): " + (", ".join(hot) if hot else "없음"))
    if mac.get("bbb_oas_bp"):
        cap.append(f"BBB OAS {num(mac['bbb_oas_bp'])}bp · 2년 백분위 {(mac.get('percentile_2y') or 0) * 100:.0f}%")
    cap.append(f'<a href="{d.get("dashboard") or "https://jinhae8971.github.io/ai-credit-radar"}">대시보드(실측 트렌드)</a> · 지수는 CDS 호가가 아닌 대리지표')
    return {"photos": [card], "caption": "\n".join(cap)}


ADAPTERS = {"ai_credit": ai_credit, "kospi_levels": kospi_levels, "kospi_wave": kospi_wave, "topsignal": topsignal, "btc_macro": btc_macro,
            "onchain_liquidity": onchain_liquidity, "bear_rally": bear_rally, "btc_wave": btc_wave, "hood_chainrev": hood_chainrev}


def build(src_id, d, root):
    fn = ADAPTERS.get(src_id)
    if not fn or not isinstance(d, dict):
        return None
    out = fn(d, root)
    out["caption"] = out["caption"][:1000]
    return out


# ───────────────────────── 대시보드 ─────────────────────────
CSS = ("body{font-family:'Noto Sans KR',system-ui,sans-serif;max-width:920px;margin:22px auto;padding:0 14px;color:#1b2233;line-height:1.6;background:#fff}"
       "h1{font-size:21px;margin:0 0 4px}h2{font-size:15px;color:#1D2B4F;margin:26px 0 8px}small,.m{color:#667;font-size:12.5px}"
       "img{max-width:100%;border:1px solid #e6e9ef;border-radius:6px}a{color:#1D2B4F}"
       ".g{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:14px}.c{border:1px solid #e6e9ef;border-radius:8px;padding:10px}"
       ".c b{font-size:14.5px}.c img{margin-top:6px}.t{white-space:pre-wrap;font-size:13.5px;background:#f6f7f9;border-radius:6px;padding:12px}")
TOPICS = [  # (id, 이름, 대시보드 경로(docs 기준), latest.json, 주기)
    ("kospi_levels", "코스피 매매기준점", "kospi-levels/", "kospi_levels/data/latest.json", "평일 08:00"),
    ("kospi_wave", "코스피 엘리어트 파동", "kospi-wave/", "kospi_wave/data/latest.json", "평일 08:00"),
    ("ai_credit", "AI 크레딧 레이더", "https://jinhae8971.github.io/ai-credit-radar/", "ai_credit/data/latest.json", "화~토 08:10"),
    ("ai_dc_power", "미국 AI 데이터센터 가동률", "ai-dc-power/", "ai_dc_power/data/latest.json", "월요일 + 변화 시"),
    ("samsung_op_cycle", "삼성전자 영업이익 사이클", "samsung-op-cycle/", "samsung_op_cycle/data/latest.json", "월요일 + 변화 시"),
    ("physical_ai", "로봇 사이클", "physical-ai/", "docs/physical-ai/data/latest.json", "월요일"),
    ("topsignal", "크립토 고점신호", "top-signal/", "topsignal/data/latest.json", "매일 08:30"),
    ("btc_macro", "BTC 매크로 레이더", "btc-macro/", "btc_macro/data/latest.json", "화~토 08:40"),
    ("onchain_liquidity", "온체인 유동성", "onchain-liquidity/", "onchain_liquidity/data/latest.json", "월요일 + 변화 시"),
    ("bear_rally", "베어랠리 레이더", "bear-rally/", "bear_rally/data/latest.json", "매일 09:05"),
    ("btc_wave", "BTC 엘리어트 파동", "btc-wave/", "btc_wave/data/latest.json", "매일 09:05"),
    ("hood_chainrev", "체인 수익 순위", "hood-chainrev/", "hood_chainrev/data/latest.json", "월요일 + 큰 변화 시"),
    ("ai_security", "AI 보안 수혜주 주간", "ai-security/", "ai_security/data/latest.json", "토요일"),
    ("airdrop_watch", "퍼프 에어드랍 감시", "airdrop-watch/", "airdrop_watch/data/latest.json", "토요일"),
    ("weekly_stock", "주간 마감 (주식·크립토)", "weekly-close/", "weekly_close/data/stock.json", "일요일"),
    ("us_close", "미증시 마감 대시보드", "us-close/", "us_close/data/latest.json", "미국 거래일 다음날"),
]


def _tg_to_html(msg):
    """텔레그램 HTML 본문을 페이지용으로: 허용 태그(b,i,a)만 남기고 나머지는 이스케이프."""
    s = html.escape(msg or "")
    s = re.sub(r"&lt;(/?)(b|i)&gt;", r"<\1\2>", s)
    s = re.sub(r"&lt;a href=&quot;(https://[^&]+?)&quot;&gt;(.*?)&lt;/a&gt;", r'<a href="\1">\2</a>', s)
    return s


def pages(root):
    """주제별 대시보드 모음(docs/hub/) + 대시보드가 없던 주제(코스피 기준점·파동) 페이지."""
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    for sid, name, path, rel_, _ in [t for t in TOPICS if t[0] in ("kospi_levels", "kospi_wave", "btc_wave")]:
        d = load(os.path.join(root, rel_))
        if not d or not os.path.exists(os.path.join(root, "docs", "cards", f"{sid}.png")):
            continue
        os.makedirs(os.path.join(root, "docs", path), exist_ok=True)
        extra = "".join(f"<h2>첨부 차트</h2><img src='../../{ph}'>" for ph in (d.get("photos") or []) if os.path.exists(os.path.join(root, ph)) and not ph.startswith("docs/cards/"))
        extra = extra.replace("../../docs/", "../").replace("../../", "https://raw.githubusercontent.com/jinhae8971/korea-etf-calmar/main/")
        with open(os.path.join(root, "docs", path, "index.html"), "w", encoding="utf-8") as f:
            f.write(f"<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{name}</title><style>{CSS}</style>"
                    f"<h1>{name}</h1><div class='m'>기준 {html.escape(str(d.get('close_date') or d.get('as_of_kst') or ''))} · 갱신 {now} KST · <a href='../hub/'>전체 대시보드</a></div>"
                    f"<h2>한눈에 보기</h2><img src='../cards/{sid}.png' alt='{name}'>"
                    + (f"<h2>지난 사이클 비교</h2><img src='../cards/{sid}_cycles.png' alt='지난 사이클'>" if os.path.exists(os.path.join(root, "docs", "cards", f"{sid}_cycles.png")) else "") + f"{extra}"
                    f"<h2>상세</h2><div class='t'>{_tg_to_html(d.get('message'))}</div></html>")
    cards = []
    for sid, name, path, rel, when in TOPICS:
        d = load(os.path.join(root, rel)) or {}
        img = None
        if os.path.exists(os.path.join(root, "docs", "cards", f"{sid}.png")):
            img = f"../cards/{sid}.png"
        else:
            ph = (d.get("photos") or (d.get("outbox") or {}).get("photos") or [None])[0]
            if ph and ph.startswith("docs/") and os.path.exists(os.path.join(root, ph)):
                img = "../" + ph[5:]
        href = path if path.startswith("http") else "../" + path
        asof = str(d.get("as_of_kst") or d.get("as_of") or d.get("date") or d.get("as_of_date") or d.get("week") or d.get("generated_at") or "")[:16]
        cards.append(f"<div class='c'><a href='{href}'><b>{name}</b></a><div class='m'>{when} · 기준 {html.escape(asof) or '-'}</div>"
                     + (f"<a href='{href}'><img src='{img}' alt='{name}' loading='lazy'></a>" if img else "") + "</div>")
    os.makedirs(os.path.join(root, "docs", "hub"), exist_ok=True)
    with open(os.path.join(root, "docs", "hub", "index.html"), "w", encoding="utf-8") as f:
        f.write(f"<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>전략 채널 대시보드</title><style>{CSS}</style>"
                f"<h1>전략 채널 대시보드</h1><div class='m'>주제별 최신 카드와 대시보드 · 갱신 {now} KST</div><div class='g' style='margin-top:14px'>{''.join(cards)}</div>"
                "<p class='m'>관측·참고용 자료이며 매수·매도 추천이 아닙니다.</p></html>")


if __name__ == "__main__":
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    only = sys.argv[1:] or list(ADAPTERS)
    for t in TOPICS:
        if t[0] in only and t[0] in ADAPTERS:
            r = build(t[0], load(os.path.join(ROOT, t[3])), ROOT)
            print(f"\n== {t[0]} {r['photos']} ({len(r['caption'])}자)\n{r['caption']}")
    pages(ROOT)
