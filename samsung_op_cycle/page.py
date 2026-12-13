"""대시보드(GitHub Pages) HTML — 값은 모두 latest.json에서 읽어 그린다(하드코딩 없음)."""
from __future__ import annotations

import html
import statistics


def _p(v, d=0):
    return "—" if v is None else f"{v:+,.{d}f}%"


def render(o: dict) -> str:
    a = o["analysis"]
    lm = a["low_mults"]; lc = a["last_confirmed"]
    e = html.escape
    kpi = [("현재가", f"{o['price']:,.0f}원", (f"주간 {o['week_chg']:+.1f}%" if o.get("week_chg") is not None else "") +
            (f" · 고점({lc['ym']}) 대비 {(o['price'] / lc['price'] - 1) * 100:+.0f}%" if lc and lc["kind"] == "H" else "")),
           ("사이클 국면", a["phase_name"], a["phase_desc"]),
           (f"{a['last_q']} 영업이익", f"{a['op_now']:.1f}조", f"YoY {_p(a['yoy_now'])} (직전 {_p(a['yoy_prev'])}" + (f", 다음 추정 {_p(a['yoy_next'])})" if a["yoy_next"] is not None else ")")),
           ("P/OP 배수", f"{a['mult_now']:.1f}배", f"과거 주가 저점 때 {lm[0]:.1f}~{lm[-1]:.1f}배 · 중앙 {statistics.median(lm):.1f}배" if lm else "")]
    cards = "".join(f'<div class="k"><div class="l">{e(l)}</div><div class="v">{e(v)}</div><div class="s">{e(s)}</div></div>' for l, v, s in kpi)
    b = a["band_now"]
    band = (f"<p class=\"note\">현재 이익(최근 4분기 {a['ttm']:.0f}조, 주당 {a['ops_ps_now']:,}원)에 과거 저점 배수를 대입하면 "
            f"<b>{b['low'][0]:,.0f}~{b['low'][1]:,.0f}원</b>(최저~중앙)이에요. 이익이 줄면 이 밴드도 함께 내려가요. 반대로 현 주가에 저점 중앙 배수를 대입하면 시장은 연 <b>{a['implied_ttm']:.0f}조</b>의 이익을 반영하고 있어요(최근 분기 연환산 {a['run_rate']:.0f}조 대비 {(a['implied_ttm'] / a['run_rate'] - 1) * 100:+.0f}%).</p>") if b["low"] else ""
    srow = "".join(
        f"<tr><td>{e(s['name'])}</td><td>{s['fwd4']:.0f}조</td><td>{' → '.join(f'{q} {_p(v)}' for q, v in s['yoy_path'][:5])}</td>"
        f"<td>{s['yoy_trough_q'] or '범위 밖'}</td><td>{'~'.join(s['low_window']) if s.get('low_window') else '—'}</td>"
        f"<td>{(format(s['low_band'][0], ',.0f') + '~' + format(s['low_band'][1], ',.0f') + '원') if s.get('low_band') else '—'}</td></tr>" for s in a["scenarios"])
    prow = "".join(
        f"<tr><td><span class=\"{'h' if r['kind'] == 'H' else 'lo'}\">{'고점' if r['kind'] == 'H' else '저점'}</span> {r['ym']}</td><td>{r['price']:,.0f}</td>"
        f"<td>{r['turn_q']} ({_p(r['turn_yoy'])})</td><td>{r['lag_q']:+d}분기</td>"
        f"<td>{('+' + str(r['op_peak_lag_q']) + '분기 뒤') if r.get('op_peak_lag_q') is not None else '—'}</td><td>{r['ttm'] or '—'}</td><td>{(str(r['mult']) + '배') if r['mult'] else '—'}</td></tr>"
        for r in a["pivots"])
    qrow = "".join(f"<tr><td>{s['q']}{' (추정)' if s['est'] else ''}</td><td>{s['op']:.2f}</td><td>{_p(s['yoy'])}</td></tr>" for s in a["series"][-12:][::-1])
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>삼성전자 영업이익 사이클</title><style>
:root{{--bg:#fafaf7;--fg:#1c1c1a;--mu:#6b6a63;--ln:#dedcd3;--card:#fff;--ac:#b06f00;--h:#c0483a;--lo:#2a6fc9}}
@media(prefers-color-scheme:dark){{:root{{--bg:#151514;--fg:#f0efec;--mu:#9a998f;--ln:#33332f;--card:#1c1c1a;--ac:#e0a030;--h:#e06c5a;--lo:#5b9bea}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.6 -apple-system,"Noto Sans KR",sans-serif}}main{{max-width:1040px;margin:0 auto;padding:20px 16px 48px}}
h1{{font-size:22px;margin:0 0 2px}}.sub{{color:var(--mu);font-size:13px;margin-bottom:16px}}h2{{font-size:16px;margin:28px 0 8px}}
.g{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}}.k{{background:var(--card);border:1px solid var(--ln);border-radius:10px;padding:12px 14px}}
.l{{color:var(--mu);font-size:12px}}.v{{font-size:22px;font-weight:700;margin:2px 0}}.s{{color:var(--mu);font-size:12.5px}}
img{{width:100%;border-radius:10px;border:1px solid var(--ln);margin-top:14px}}.t{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}}
th,td{{padding:7px 9px;border-bottom:1px solid var(--ln);text-align:right;white-space:nowrap}}th:first-child,td:first-child{{text-align:left}}th{{color:var(--mu);font-weight:600;font-size:12px}}
.h{{color:var(--h);font-weight:700}}.lo{{color:var(--lo);font-weight:700}}.note{{color:var(--mu);font-size:13px}}b{{color:var(--ac)}}
</style></head><body><main>
<h1>삼성전자 영업이익 사이클</h1><div class="sub">주가 · 분기 영업이익 · 영업이익 증가율(YoY)로 보는 고점·저점 구간 — {e(o['as_of_kst'])} KST 갱신 (주가 {e(o['price_date'])} 종가)</div>
<div class="g">{cards}</div>
<img src="img/chart.png?v={e(o['date'])}" alt="주가, 분기 영업이익과 증가율, P/OP 배수 차트">
<h2>저점 구간 가늠 — 이익 시나리오별</h2>{band}
<div class="t"><table><tr><th>이후 분기 이익 가정</th><th>향후 4분기 합</th><th>증가율(YoY) 경로</th><th>증가율 저점</th><th>주가 저점 구간</th><th>저점 배수 밴드</th></tr>{srow}</table></div>
<p class="note">증권사 추정은 {e(', '.join(a['est_q']) or '없음')}까지만 반영하고, 그 뒤는 마지막 분기 이익에 가정한 변화율을 기계적으로 이어 붙였어요. 주가 저점 구간은 '증가율 저점 분기'에서 과거 중앙 시차({a['lag_low_q']:+.1f}분기, +면 주가가 먼저)를 뺀 분기의 앞뒤 1분기예요.</p>
<h2>과거 고점·저점 검증</h2>
<div class="t"><table><tr><th>주가 전환(월)</th><th>주가(원)</th><th>증가율 전환 분기</th><th>시차(주가→증가율)</th><th>이익 금액 고점</th><th>당시 4분기 합(조)</th><th>P/OP</th></tr>{prow}</table></div>
<p class="note">고점·저점은 월 종가가 고점에서 25% 이상 내리거나 저점에서 33% 이상 올라야 확정해요. 시차가 0이면 주가와 증가율이 같은 분기에 꺾였다는 뜻이에요. 표본이 적어(고점 {len(a['high_mults'])}회·저점 {len(lm)}회) 범위로만 봐 주세요.</p>
<h2>최근 분기 실적</h2><div class="t"><table><tr><th>분기</th><th>영업이익(조원)</th><th>YoY</th></tr>{qrow}</table></div>
<p class="note">데이터: {e(' · '.join(o['sources']))}. 2025Q2 이전 분기 영업이익은 공시 기준 시드 값이에요. 과거 관계에 현재 위치를 대입한 참고 자료이며 투자 권유가 아니에요.</p>
</main></body></html>"""
