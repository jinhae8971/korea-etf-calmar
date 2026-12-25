"""실현 축 — SEC XBRL 에서 매출·재고·영업이익을 분기 시계열로.

`frame` 필드는 희소하므로 쓰지 않는다. start/end 기간 80~100일로 분기 항목을
직접 골라내고, 같은 분기가 여러 번 보고되면 가장 늦게 제출된 값을 쓴다.
회계연도 4분기는 10-K 에 연간 합계로만 나오므로 연간값에서 앞 세 분기를 빼서 구한다.
태그는 기업마다 다르고 같은 기업도 도중에 바꾼다. 가장 최근 분기까지 있는 태그를 쓴다.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta

from .http_client import fetch_json

CONCEPTS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ),
    "inventory": ("InventoryNet", "InventoryGross"),
    "operating_income": ("OperatingIncomeLoss",),
}
INSTANT = {"inventory"}


def _day(s: str):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _quarter(end: str) -> str:
    """기간 한가운데(종료일 45일 전)가 속한 달력 분기.

    52·53주 회계(ZBRA·CGNX 등)는 같은 분기가 해마다 9월 말이나 10월 초에 끝난다.
    종료일로 이름을 붙이면 한 분기씩 밀려 전년 비교가 어긋난다.
    """
    d = _day(end) - timedelta(days=45)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


def _latest(facts: list[tuple], until: str = "9999") -> dict[str, tuple]:
    """종료 분기별로 until 까지 제출된 것 중 가장 늦은 값. 항목은 (제출일, 값, 시작일, 종료일)."""
    out: dict[str, tuple] = {}
    for fact in facts:
        q = _quarter(fact[3])
        if fact[0] <= until and (q not in out or fact[0] > out[q][0]):
            out[q] = fact
    return out


def fourth_quarters(facts: list[tuple], annuals: dict, allow_negative: bool) -> dict[str, float]:
    """연간값 - 앞 세 분기. 세 분기가 빠짐없이 이어질 때만 계산한다.

    사업 매각 등으로 분기 값이 나중에 고쳐 공시되면 연간값과 기준이 어긋난다.
    그래서 분기 값은 그 연간값이 제출된 날까지 나온 것만 쓴다.
    """
    out: dict[str, float] = {}
    for end, (filed, total, start) in annuals.items():
        parts = sorted((s, e, v) for _, v, s, e in _latest(facts, filed).values()
                       if (_day(s) - _day(start)).days >= -7 and (_day(end) - _day(e)).days >= 60)
        if len(parts) != 3 or abs((_day(parts[0][0]) - _day(start)).days) > 7:
            continue
        if any(abs((_day(b[0]) - _day(a[1])).days) > 7 for a, b in zip(parts, parts[1:])):
            continue
        if not 80 <= (_day(end) - _day(parts[2][1])).days <= 100:
            continue
        value = total - sum(v for _, _, v in parts)
        if value > 0 or allow_negative:
            out[_quarter(end)] = value
    return out


def concept_series(cik: str, concept: str) -> dict[str, float]:
    instant = concept in INSTANT
    best: dict[str, float] = {}
    for tag in CONCEPTS[concept]:
        try:
            payload = fetch_json(
                f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/us-gaap/{tag}.json",
                headers={"Accept": "application/json"},
            )
        except Exception:  # noqa: BLE001
            continue
        facts: list[tuple] = []
        annuals: dict[str, tuple] = {}
        for entry in payload.get("units", {}).get("USD") or []:
            end, val = entry.get("end"), entry.get("val")
            if not end or val is None:
                continue
            start = entry.get("start")
            filed = entry.get("filed", "")
            if not instant:
                if not start:
                    continue
                span = (_day(end) - _day(start)).days
                if 350 <= span <= 380 and (end not in annuals or filed > annuals[end][0]):
                    annuals[end] = (filed, float(val), start)
                if not (80 <= span <= 100):
                    continue
            facts.append((filed, float(val), start, end))
        series = {q: fact[1] for q, fact in _latest(facts).items()}
        # 회사가 4분기를 따로 공시했으면 그 값을 그대로 둔다
        for q, v in fourth_quarters(facts, annuals, concept != "revenue").items():
            series.setdefault(q, v)
        # 옛 태그에는 과거 분기만 남는다 (NVDA 는 2020Q1, TER 는 2020Q4 에서 멈춘 값을 쓰고 있었다)
        if len(series) >= 6 and (not best or max(series) > max(best)):
            best = series
    return best


def collect(ciks: dict[str, str], cache_path: str) -> tuple[dict, dict]:
    """반환: ({ticker: {concept: {quarter: value}}}, 상태)"""
    cache = {}
    if os.path.exists(cache_path):
        try:
            with open(cache_path, encoding="utf-8") as handle:
                cache = json.load(handle)
        except (json.JSONDecodeError, OSError):
            cache = {}

    fresh = stale = 0
    for ticker, cik in ciks.items():
        got = {}
        for concept in CONCEPTS:
            series = concept_series(cik, concept)
            time.sleep(0.15)
            if series:
                got[concept] = series
        if got:
            cache[ticker] = got
            fresh += 1
        elif ticker in cache:
            stale += 1

    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    tmp = f"{cache_path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(cache, handle, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, cache_path)

    mode = "OK" if fresh and not stale else ("DEGRADED" if fresh else "CACHE_ONLY")
    return cache, {"mode": mode, "fresh": fresh, "from_cache": stale}
