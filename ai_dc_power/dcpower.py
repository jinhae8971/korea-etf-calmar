#!/usr/bin/env python3
"""미국 AI 데이터센터 가동률 — 계획 IT 전력 중 얼마나 켜졌나 (2026-11-30 영길님 요청).

데이터: Epoch AI Frontier Data Centers (CC BY 4.0) — 위성사진·인허가·공시로 추정한 사이트별 공사·가동 타임라인.
지표: 미국 사이트 중 최대 IT 전력 도달 시점이 2026~2030년인 곳(코호트)의
      Σ(오늘 기준 가장 최근 타임라인 값) ÷ Σ(최대 IT 전력) — 전력 가중, 계단식.
      Rafiki research 차트와 같은 정의(2026-11-30: 68곳 · 가동 11,063 / 계획 32,136 MW · 34.4% 일치 확인).
발송: Brief Hub on_change(08:20 이후) — state = 가동률(0.1%p) + 마지막 '일정 변화가 있던 Epoch 판'.
      매주 월요일 정기 1회 + 둘 중 하나가 바뀐 날 즉시(2026-11-30 월요일 정기 추가). 처음 보는 Epoch 판과 직전 판을 비교해 지연·앞당김·용량 변경·편입·편출을 잡는다.
산출: ai_dc_power/data/latest.json(message·photos·state) · history.json(일별) · sites.json(전일 기준값) · versions.json(판별 요약)
      docs/ai-dc-power/index.html · docs/ai-dc-power/img/chart.png
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
DOCS = os.path.join(ROOT, "docs", "ai-dc-power")
UA = "Mozilla/5.0 (compatible; korea-etf-calmar ai-dc-power; +https://github.com/jinhae8971/korea-etf-calmar)"
WD = "월화수목금토일"
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


# ---------------------------------------------------------------- 파싱·계산 (순수 함수 — 테스트 대상)
def parse_timelines(text: str) -> dict[str, list[tuple[date, float]]]:
    out: dict[str, list[tuple[date, float]]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        name, d = (r.get("Data center") or "").strip(), (r.get("Date") or "").strip()
        if not name or not re.match(r"\d{4}-\d{2}-\d{2}", d):
            continue
        try:
            mw = float(r.get("IT power (MW)") or 0)
        except ValueError:
            mw = 0.0
        out.setdefault(name, []).append((date.fromisoformat(d[:10]), mw))
    for pts in out.values():
        pts.sort(key=lambda p: p[0])
    return out


def clean_owner(raw: str) -> str:
    first = (raw or "").split(",")[0]
    return re.sub(r"\s*#\w+", "", first).strip() or "?"


def parse_sites(text: str) -> dict[str, dict]:
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        name = (r.get("Name") or "").strip()
        if name:
            out[name] = {"country": (r.get("Country") or "").strip(), "owner": clean_owner(r.get("Owner") or ""),
                         "project": (r.get("Project") or "").strip()}
    return out


def value_at(pts: list[tuple[date, float]], day: date) -> float:
    """계단식: day 이전(포함) 가장 최근 타임라인 값, 없으면 0."""
    v = 0.0
    for d, mw in pts:
        if d > day:
            break
        v = mw
    return v


def summarize(tl: dict, sites: dict, country: str) -> dict[str, dict]:
    """국가 필터 후 사이트별 최대 IT 전력·도달일(최대값에 처음 닿는 날)."""
    out = {}
    for name, pts in tl.items():
        meta = sites.get(name)
        if not meta or country not in meta["country"]:
            continue
        mx = max((mw for _, mw in pts), default=0.0)
        if mx <= 0:
            continue
        t_max = next(d for d, mw in pts if mw >= mx - 1e-9)
        out[name] = {"max": mx, "t_max": t_max, "pts": pts, "owner": meta["owner"]}
    return out


def in_cohort(s: dict, years: tuple[int, int]) -> bool:
    return years[0] <= s["t_max"].year <= years[1]


def cohort(summary: dict, years: tuple[int, int]) -> dict[str, dict]:
    return {k: v for k, v in summary.items() if in_cohort(v, years)}


def totals(coh: dict, day: date) -> tuple[float, float]:
    return sum(value_at(s["pts"], day) for s in coh.values()), sum(s["max"] for s in coh.values())


def pct(now_mw: float, plan_mw: float) -> float:
    return now_mw / plan_mw * 100 if plan_mw else 0.0


def step_series(coh: dict, start: date, end: date) -> list[tuple[date, float]]:
    """가동률 계단 시계열 — 값이 바뀌는 날짜만(시작·끝 포함)."""
    days = sorted({start, end} | {d for s in coh.values() for d, _ in s["pts"] if start < d < end})
    plan = sum(s["max"] for s in coh.values())
    return [(d, pct(sum(value_at(s["pts"], d) for s in coh.values()), plan)) for d in days]


def reach_dates(series: list[tuple[date, float]], today: date, levels) -> dict[str, str | None]:
    """계획대로 갈 때 각 수준(%)에 처음 닿는 달. 이미 넘었으면 '도달', 계획 안에서 못 닿으면 None."""
    now_v = 0.0
    for d, v in series:
        if d > today:
            break
        now_v = v
    out = {}
    for lv in levels:
        if now_v >= lv - 1e-9:
            out[str(lv)] = "도달"
            continue
        hit = next((d for d, v in series if d > today and v >= lv - 1e-9), None)
        out[str(lv)] = hit.strftime("%Y-%m") if hit else None
    return out


def next_step(pts: list[tuple[date, float]], today: date) -> tuple[date, float] | None:
    cur = value_at(pts, today)
    return next(((d, mw) for d, mw in pts if d > today and mw > cur + 1e-9), None)


def version_summary(summary: dict, years) -> dict[str, list]:
    return {k: [round(v["max"], 1), v["t_max"].isoformat(), in_cohort(v, years)] for k, v in summary.items()}


def diff_versions(old: dict, new: dict, delay_days: int, cap_pct: float) -> list[dict]:
    """직전 Epoch 판 대비 일정 변화 — 코호트에 걸친 사이트만."""
    ch = []
    for name in sorted(set(old) | set(new)):
        o, n = old.get(name), new.get(name)
        if not (o and o[2]) and not (n and n[2]):
            continue
        if o is None:
            ch.append({"kind": "added", "name": name, "to": n[1], "mw": n[0]})
            continue
        if n is None:
            ch.append({"kind": "removed", "name": name, "from": o[1], "mw": o[0]})
            continue
        if o[2] != n[2]:
            ch.append({"kind": "added" if n[2] else "removed", "name": name, "from": o[1], "to": n[1], "mw": n[0]})
        dd = (date.fromisoformat(n[1]) - date.fromisoformat(o[1])).days
        if dd >= delay_days:
            ch.append({"kind": "delay", "name": name, "from": o[1], "to": n[1], "days": dd})
        elif dd <= -delay_days:
            ch.append({"kind": "advance", "name": name, "from": o[1], "to": n[1], "days": dd})
        if o[0] and abs(n[0] - o[0]) / o[0] * 100 >= cap_pct:
            ch.append({"kind": "capacity", "name": name, "from_mw": o[0], "to_mw": n[0]})
    return ch


def state_of(ratio: float, chg_ver: str) -> str:
    return f"{ratio:.1f}|{chg_ver[:8]}"


def contributions(today_vals: dict, base_vals: dict) -> list[tuple[str, float]]:
    out = [(k, today_vals.get(k, 0.0) - base_vals.get(k, 0.0)) for k in set(today_vals) | set(base_vals)]
    return sorted([c for c in out if abs(c[1]) >= 0.5], key=lambda c: (-abs(c[1]), c[0]))


# ---------------------------------------------------------------- 문구
def fmt_mw(v: float) -> str:
    return f"{v:,.0f}"


def ym(iso: str) -> str:
    return iso[:7]


def build_message(ctx: dict) -> str:
    t = ctx["today"]
    lines = [f"<b>미국 AI 데이터센터 가동률</b> · {t:%m/%d}({WD[t.weekday()]})"]
    prev = ctx.get("prev")
    head = f"<b>{ctx['ratio']:.1f}%</b>"
    if prev:
        pd_ = date.fromisoformat(prev["date"])
        when = "전일" if pd_ == t - timedelta(days=1) else f"{pd_:%m/%d}"
        head += f" ({when} {prev['ratio']:.1f}%, {ctx['ratio'] - prev['ratio']:+.1f}%p)"
    else:
        head += " (첫 집계)"
    head += f" · 가동 {fmt_mw(ctx['now_mw'])} / 계획 {fmt_mw(ctx['plan_mw'])} MW · {ctx['n']}곳"
    lines.append(head)
    ups = [c for c in ctx.get("contrib", []) if c[1] > 0]
    downs = [c for c in ctx.get("contrib", []) if c[1] < 0]
    proj = ctx.get("projected", set())
    if ups:
        items = ", ".join(f"{html.escape(n)} +{fmt_mw(v)}{'(예정일 도래)' if n in proj else ''}" for n, v in ups[:3])
        more = f" 외 {len(ups) - 3}곳" if len(ups) > 3 else ""
        lines.append(f"가동 +{fmt_mw(sum(v for _, v in ups))} MW — {items}{more}")
    if downs:
        items = ", ".join(f"{html.escape(n)} {fmt_mw(v)}" for n, v in downs[:3])
        lines.append(f"하향 {fmt_mw(sum(v for _, v in downs))} MW — {items}")
    if prev and abs(ctx["plan_mw"] - prev["plan_mw"]) >= 1:
        lines.append(f"계획 전력 {fmt_mw(prev['plan_mw'])} → {fmt_mw(ctx['plan_mw'])} MW · 대상 {prev['n']} → {ctx['n']}곳")
    ch = ctx.get("changes") or []
    if ch:
        lab = {"delay": "지연", "advance": "앞당김", "capacity": "용량 변경", "added": "편입", "removed": "편출"}
        cnt = " · ".join(f"{lab[k]} {sum(1 for c in ch if c['kind'] == k)}" for k in lab if any(c["kind"] == k for c in ch))
        ex = []
        for c in ch[:3]:
            n = html.escape(c["name"])
            if c["kind"] in ("delay", "advance"):
                ex.append(f"{n} {ym(c['from'])}→{ym(c['to'])}")
            elif c["kind"] == "capacity":
                ex.append(f"{n} {fmt_mw(c['from_mw'])}→{fmt_mw(c['to_mw'])} MW")
            else:
                ex.append(f"{n} {lab[c['kind']]}")
        upd = ctx.get("epoch_updated") or ctx["today"].isoformat()
        lines.append(f"Epoch 갱신({upd}) 일정 변화 — {cnt}: " + " · ".join(ex) + (" 외" if len(ch) > 3 else ""))
    reach = ctx.get("reach") or {}
    tail = f"다음 90일 +{fmt_mw(ctx['next90'])} MW 예정"
    nxt = next(((k, v) for k, v in reach.items() if v and v != "도달"), None)
    if nxt:
        tail += f" · {nxt[0]}% 도달 예정 {nxt[1]}"
    tail += f" · 연초 대비 {ctx['base_pp']:+.1f}%p"
    lines.append(tail)
    lines.append(f'<a href="{ctx["pages_url"]}">대시보드</a> · 데이터 Epoch AI(CC BY 4.0)')
    return "\n".join(lines)


# ---------------------------------------------------------------- 입출력
def fetch(url: str, tries: int = 3) -> str:
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"{url}: {err}")


def epoch_updated(page_html: str) -> str | None:
    m = re.search(r"Updated\s+([A-Za-z]{3,9})\.?\s+(\d{1,2}),\s+(\d{4})", page_html or "")
    if not m or m.group(1)[:3].lower() not in MONTHS:
        return None
    return date(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2))).isoformat()


def load(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def dump(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def run(cfg: dict, tl_text: str, sites_text: str, page_html: str, now: datetime, render: bool = True) -> dict:
    today = now.date()
    years = tuple(cfg["cohort_years"])
    tl, sites = parse_timelines(tl_text), parse_sites(sites_text)
    summ = summarize(tl, sites, cfg["country"])
    coh = cohort(summ, years)
    if not coh:
        raise RuntimeError("코호트가 비었습니다 — Epoch CSV 형식 변경 의심")
    now_mw, plan_mw = totals(coh, today)
    ratio = pct(now_mw, plan_mw)
    base_mw, _ = totals(coh, date.fromisoformat(cfg["base_date"]))
    series = step_series(coh, date.fromisoformat(cfg["base_date"]), date(years[1], 12, 31))
    reach = reach_dates(series, today, cfg["reach_levels"])
    next90 = totals(coh, today + timedelta(days=cfg["horizon_days"]))[0] - now_mw

    # Epoch 판 — 처음 보면 직전 판과 비교해 일정 변화를 남긴다
    ver = hashlib.sha256((tl_text + "\n" + sites_text).encode()).hexdigest()[:12]
    vfile = os.path.join(DATA, "versions.json")
    vs = load(vfile, {"latest": "", "chg_ver": "", "log": [], "summaries": {}})
    upd = epoch_updated(page_html)
    vsum = version_summary(summ, years)
    if ver != vs.get("latest"):
        prev_sum = vs["summaries"].get(vs.get("latest") or "", None)
        changes = diff_versions(prev_sum, vsum, cfg["delay_days"], cfg["capacity_change_pct"]) if prev_sum else []
        vs["log"] = (vs.get("log") or [])[-49:] + [{"hash": ver, "first_seen": today.isoformat(), "epoch_updated": upd,
                                                    "n": len(coh), "plan_mw": round(plan_mw, 1), "changes": changes}]
        if changes:
            vs["chg_ver"] = ver
        vs["summaries"] = {k: v for k, v in vs["summaries"].items() if k == vs.get("latest")} | {ver: vsum}
        vs["latest"] = ver
    cur = next(e for e in reversed(vs["log"]) if e["hash"] == ver)
    if upd and not cur.get("epoch_updated"):
        cur["epoch_updated"] = upd
    changes_today = cur["changes"] if cur["first_seen"] == today.isoformat() else []

    # 전일 기준값(같은 날 재실행해도 같은 비교가 나오게 base 를 고정)
    sfile = os.path.join(DATA, "sites.json")
    sj = load(sfile, {})
    today_vals = {k: round(value_at(s["pts"], today), 1) for k, s in coh.items()}
    if sj.get("date") == today.isoformat():
        base_vals, base_date = sj.get("base_values") or {}, sj.get("base_date")
    else:
        base_vals, base_date = (sj.get("values") or {}), sj.get("date")
    contrib = contributions(today_vals, base_vals) if base_date else []
    cut = date.fromisoformat(cur.get("epoch_updated") or cur["first_seen"])
    projected = {k for k, d in contrib if d > 0 and any(cut < dd <= today for dd, _ in coh[k]["pts"])}

    hfile = os.path.join(DATA, "history.json")
    hist = [h for h in load(hfile, []) if h.get("date") != today.isoformat()]
    prev = hist[-1] if hist else None
    entry = {"date": today.isoformat(), "ratio": round(ratio, 2), "now_mw": round(now_mw, 1), "plan_mw": round(plan_mw, 1),
             "n": len(coh), "version": ver}
    hist.append(entry)

    ctx = {"today": today, "ratio": ratio, "prev": prev, "now_mw": now_mw, "plan_mw": plan_mw, "n": len(coh),
           "contrib": contrib, "projected": projected, "changes": changes_today, "reach": reach, "next90": next90,
           "base_pp": ratio - pct(base_mw, plan_mw), "pages_url": cfg["pages_url"], "epoch_updated": cur.get("epoch_updated")}
    message = build_message(ctx)

    rows = []
    for k, s in sorted(coh.items(), key=lambda kv: -kv[1]["max"]):
        nx = next_step(s["pts"], today)
        rows.append({"name": k, "owner": s["owner"], "now_mw": today_vals[k], "plan_mw": round(s["max"], 1),
                     "pct": round(today_vals[k] / s["max"] * 100, 1), "full": s["t_max"].isoformat(),
                     "next": {"date": nx[0].isoformat(), "mw": round(nx[1], 1)} if nx else None})
    photos = []
    if render:
        try:
            import charts  # noqa: WPS433 — matplotlib 이 없으면 차트 없이 진행
            img = os.path.join(DOCS, "img", "chart.png")
            charts.render(img, series, today, ratio, now_mw, plan_mw, ctx["base_pp"], next90, reach, rows[:6], len(coh))
            photos = ["docs/ai-dc-power/img/chart.png"]
        except Exception as e:  # noqa: BLE001
            print(f"[warn] 차트 생략: {e}")

    latest = {"as_of_kst": now.strftime("%Y-%m-%d %H:%M"), "date": today.isoformat(), "ratio": round(ratio, 2),
              "now_mw": round(now_mw, 1), "plan_mw": round(plan_mw, 1), "n_sites": len(coh), "base_pp": round(ctx["base_pp"], 2),
              "next90_mw": round(next90, 1), "reach": reach, "state": state_of(ratio, vs.get("chg_ver") or ""), "alert": False,
              "contrib": [[k, round(v, 1)] for k, v in contrib[:10]], "changes_today": changes_today,
              "epoch": {"version": ver, "first_seen": cur["first_seen"], "updated": cur.get("epoch_updated")},
              "pages_url": cfg["pages_url"], "source": cfg["urls"]["page"], "message": message, "photos": photos,
              "photo_caption": f"미국 AI 데이터센터 가동률 {ratio:.1f}% · {today:%m/%d}"}
    dump(os.path.join(DATA, "latest.json"), latest)
    dump(hfile, hist)
    dump(sfile, {"date": today.isoformat(), "values": today_vals, "base_date": base_date, "base_values": base_vals})
    dump(vfile, vs)
    write_page(latest, rows, hist, vs, series, today)
    return latest


# ---------------------------------------------------------------- 대시보드
def write_page(latest: dict, rows: list, hist: list, vs: dict, series, today: date) -> None:
    e = html.escape
    lab = {"delay": "지연", "advance": "앞당김", "capacity": "용량 변경", "added": "편입", "removed": "편출"}
    kp = [(f"{latest['ratio']:.1f}%", "가동률(전력 가중)"), (f"{latest['now_mw']:,.0f} MW", "현재 가동 IT 전력"),
          (f"{latest['plan_mw']:,.0f} MW", "계획 IT 전력 합계"), (f"{latest['base_pp']:+.1f}%p", "2026-01-01 대비"),
          (f"+{latest['next90_mw']:,.0f} MW", "다음 90일 가동 예정")]
    reach = " · ".join(f"{k}% {v}" for k, v in latest["reach"].items() if v)
    kpis = "".join(f'<div class="kpi"><b>{e(v)}</b><span>{e(t)}</span></div>' for v, t in kp)
    trs = "".join(
        f"<tr><td>{e(r['name'])}<div class=muted>{e(r['owner'])}</div></td><td class=num>{r['now_mw']:,.0f}</td>"
        f"<td class=num>{r['plan_mw']:,.0f}</td><td class=bar><i style='width:{min(100, r['pct']):.0f}%'></i><em>{r['pct']:.0f}%</em></td>"
        f"<td>{r['full'][:7]}</td><td>{(r['next']['date'] + ' · ' + format(r['next']['mw'], ',.0f') + ' MW') if r['next'] else '—'}</td></tr>"
        for r in rows)
    chg = []
    for v in reversed(vs.get("log") or []):
        for c in v.get("changes") or []:
            if c["kind"] in ("delay", "advance"):
                d = f"{c['from'][:7]} → {c['to'][:7]}"
            elif c["kind"] == "capacity":
                d = f"{c['from_mw']:,.0f} → {c['to_mw']:,.0f} MW"
            else:
                d = (c.get("to") or c.get("from") or "")[:7]
            chg.append(f"<tr><td>{e(v.get('epoch_updated') or v['first_seen'])}</td><td>{lab[c['kind']]}</td><td>{e(c['name'])}</td><td>{e(d)}</td></tr>")
    chg_html = ("<table><tr><th>Epoch 갱신</th><th>구분</th><th>사이트</th><th>내용</th></tr>" + "".join(chg[:40]) + "</table>") if chg \
        else "<p class=muted>아직 비교할 이전 판이 없습니다 — 다음 Epoch 갱신부터 지연·앞당김·편입·편출을 기록합니다.</p>"
    moves = [(h, p) for p, h in zip(hist, hist[1:]) if round(h["ratio"], 1) != round(p["ratio"], 1)][-15:]
    mv_html = "".join(f"<tr><td>{h['date']}</td><td class=num>{p['ratio']:.1f}% → {h['ratio']:.1f}%</td>"
                      f"<td class=num>{h['now_mw'] - p['now_mw']:+,.0f} MW</td></tr>" for h, p in reversed(moves)) \
        or "<tr><td colspan=3 class=muted>기록 시작 — 가동률이 바뀌면 여기에 쌓입니다.</td></tr>"
    page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>미국 AI 데이터센터 가동률</title>
<meta property="og:title" content="미국 AI 데이터센터 가동률 {latest['ratio']:.1f}% — {latest['date']}">
<meta property="og:description" content="계획 IT 전력 중 가동 비율 · {latest['n_sites']}곳 · Epoch AI Frontier Data Centers">
<style>
:root{{color-scheme:light;--bg:#f9f9f7;--card:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--line:#e1e0d9;--acc:#2a62ab;--fill:#e7eef8}}
@media (prefers-color-scheme:dark){{:root{{color-scheme:dark;--bg:#0d0d0d;--card:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#898781;--line:#2c2c2a;--acc:#5598e7;--fill:#1f2a38}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI","Apple SD Gothic Neo","Malgun Gothic",sans-serif;line-height:1.55}}
main{{max-width:1040px;margin:0 auto;padding:22px 16px 60px}}h1{{font-size:22px;margin:0 0 4px}}h2{{font-size:17px;margin:30px 0 10px}}
.sub{{color:var(--ink2);font-size:13.5px}}.muted{{color:var(--muted);font-size:12.5px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}}.kpi b{{display:block;font-size:21px}}.kpi:first-child b{{color:var(--acc);font-size:26px}}
.kpi span{{color:var(--muted);font-size:12.5px}}img{{width:100%;height:auto;border-radius:10px;border:1px solid var(--line)}}
.wrap{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;font-size:13.5px}}th,td{{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}
th{{color:var(--ink2);font-weight:600}}.num{{text-align:right;white-space:nowrap}}td.bar{{min-width:120px;position:relative}}
td.bar i{{display:block;height:16px;background:var(--acc);border-radius:3px;opacity:.85}}td.bar{{background:linear-gradient(var(--fill),var(--fill)) no-repeat left 10px/100% 16px}}
td.bar em{{font-style:normal;font-size:12px;color:var(--ink2)}}a{{color:var(--acc)}}td:first-child{{min-width:170px}}@media (max-width:640px){{th:nth-child(6),td:nth-child(6){{display:none}}}}
</style></head><body><main>
<h1>미국 AI 데이터센터, 계획 전력 중 얼마나 켜졌나</h1>
<div class="sub">최대 IT 전력 도달 예정이 {e(str(CFG_YEARS[0]))}~{e(str(CFG_YEARS[1]))}년인 미국 AI 데이터센터 {latest['n_sites']}곳의 가동 IT 전력 ÷ 계획 IT 전력(전력 가중·계단식) · 기준일 {latest['date']} · 갱신 {e(latest['as_of_kst'])} KST</div>
<div class="card kpis">{kpis}</div>
<div class="muted">계획대로 가면 도달 예정: {e(reach or '—')} · Epoch 데이터 갱신 {e(latest['epoch'].get('updated') or '?')}</div>
<h2>가동률 추이와 계획 경로</h2><img src="img/chart.png?v={latest['epoch']['version']}-{latest['date']}" alt="가동률 차트">
<h2>가동률 변화 기록</h2><div class="card wrap"><table><tr><th>날짜</th><th class=num>가동률</th><th class=num>가동 전력 변화</th></tr>{mv_html}</table></div>
<h2>Epoch 갱신별 일정 변화</h2><div class="card wrap">{chg_html}</div>
<h2>사이트별 진척 ({latest['n_sites']}곳, 계획 전력 순)</h2>
<div class="card wrap"><table><tr><th>사이트 · 소유</th><th class=num>가동 MW</th><th class=num>계획 MW</th><th>진척</th><th>최대 전력 도달</th><th>다음 단계</th></tr>{trs}</table></div>
<h2>계산 방법</h2><div class="card sub">
<p>각 사이트의 Epoch 타임라인에서 오늘 이전 가장 최근 IT 전력 값을 '가동'으로, 타임라인 최대값을 '계획'으로 보고 합산합니다(계단식). 오늘이 지난 예정 시점의 값도 포함되므로, Epoch가 데이터를 갱신하지 않아도 예정일이 지나면 숫자가 바뀝니다.</p>
<p>위성사진·인허가·공시로 추정한 값이며 실측 전력이 아닙니다. 일정 변화는 Epoch 판이 바뀔 때 직전 판과 비교해 최대 전력 도달일이 {DELAY_DAYS}일 이상 밀리거나 당겨진 곳, 계획 용량이 5% 이상 바뀐 곳, 대상에 들어오거나 빠진 곳을 기록합니다.</p>
<p>데이터: <a href="{e(latest['source'])}">Epoch AI, Frontier Data Centers</a> (CC BY 4.0). 지표 정의는 Rafiki research 차트와 같습니다.</p></div>
</main></body></html>"""
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


CFG_YEARS = (2026, 2030)
DELAY_DAYS = 28


def main() -> int:
    global CFG_YEARS, DELAY_DAYS
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv-dir", help="Epoch CSV 를 내려받지 않고 이 폴더의 파일을 쓴다(로컬 점검용)")
    ap.add_argument("--now", help="KST 시각 지정 예: 2026-11-30T07:45")
    ap.add_argument("--no-chart", action="store_true")
    a = ap.parse_args()
    cfg = load(os.path.join(HERE, "settings.json"), {})
    CFG_YEARS, DELAY_DAYS = tuple(cfg["cohort_years"]), cfg["delay_days"]
    now = datetime.fromisoformat(a.now).replace(tzinfo=KST) if a.now else datetime.now(KST)
    if a.csv_dir:
        rd = lambda n: open(os.path.join(a.csv_dir, n), encoding="utf-8").read()  # noqa: E731
        tl_text, sites_text, page = rd("data_center_timelines.csv"), rd("data_centers.csv"), ""
    else:
        try:
            tl_text, sites_text = fetch(cfg["urls"]["timelines"]), fetch(cfg["urls"]["sites"])
        except RuntimeError as e:
            print(f"[error] Epoch 데이터 내려받기 실패 — 이번 회차는 쓰지 않음: {e}")
            return 0
        try:
            page = fetch(cfg["urls"]["page"], tries=2)
        except RuntimeError:
            page = ""
    sys.path.insert(0, HERE)
    out = run(cfg, tl_text, sites_text, page, now, render=not a.no_chart)
    print(f"{out['date']} 가동률 {out['ratio']:.1f}% · 가동 {out['now_mw']:,.0f} / 계획 {out['plan_mw']:,.0f} MW · {out['n_sites']}곳 · "
          f"state {out['state']} · Epoch {out['epoch']}")
    print(out["message"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
