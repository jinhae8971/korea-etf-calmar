"""tech_radar 선별·정제 단계 (2026-12-02 영길님 지적 반영).

"새로운 게 올라왔다고만 주면 안 돼 — 기존 SOTA 대비 성능 차이·핵심 기능 차이를 요약해서 같이 보여줘야지."

두 단계로 나눈다 — 판단은 Claude, 수집·검증·발송은 Actions.
  1. 수집(Actions, 07:41) — 새 항목마다 원문(모델 카드의 소개·벤치·라이선스 절, 연결 논문 초록, 논문 초록, 릴리스 노트
     +저장소 라이선스, PR 본문, 리더보드 README 변경분)과 주제별 공식 리더보드 기준표(OCR: OmniDocBench, L2: RouterArena,
     특화 툴: BFCL — 매번 새로 읽음)를 모아 data/inbox.json 에 올린다.
  2. 요약(예약 Claude 작업, 07:52) — BRIEF_RULES.md 대로 항목마다 무엇·SOTA 대비·핵심 차이·우리 과제 + 중요도(1~5)를
     data/briefs.json 에 쓰고 `radar.py --mode check` 로 점검한 뒤 tech_radar/.run 을 "send" 로 바꿔 push 한다.
  3. 발송(Actions, send) — 근거에 없는 숫자가 든 문장은 지우고(반올림만 허용), 중요도 3 이상만 보낸다(5 는 [주목]).
     나머지는 '제외 N건: 이름(사유)' 한 줄. 요약이 없는 항목은 나열해서 보내지 않고 다음 날 다시 다룬다.
  4. 주간 요약(2026-12-14 영길님 요청 "매주 월요일에는 직전 한주 요약해서 가장 중요한 정보들만 모아서 다시 한번 보내줘")
     — 발송한 항목(검증된 요약 그대로)을 data/archive.json 에 쌓고, 월요일 예약 Claude 작업이 WEEKLY_RULES.md 대로
     지난주(월~일) 항목 중 핵심을 골라 data/weekly.json 을 쓰면 Actions(weekly)가 다시 검증해 보낸다.
(처음엔 GitHub Models 로 요약하려 했으나 2026-07-30 서비스가 종료돼 이 구조로 바꿈 — 새 시크릿 없음.)
"""
from __future__ import annotations

import base64
import csv
import html
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser

KST = timezone(timedelta(hours=9))
HF = "https://huggingface.co"
GH_API = "https://api.github.com"

KIND_ORDER = {"model": 0, "paper": 1, "pr": 2, "readme": 3, "release": 4}
KIND_KO = {"model": "모델", "paper": "논문", "release": "릴리스", "pr": "모델 지원 PR", "readme": "리더보드 갱신"}
FIELDS = ("what", "perf", "diff", "for_us")
LABELS = {
    "model": ("무엇", "SOTA 대비", "핵심 차이", "우리 과제"),
    "paper": ("무엇", "SOTA 대비", "핵심 차이", "우리 과제"),
    "release": ("무엇", "성능 변화", "핵심 변경", "우리 과제"),
    "pr": ("무엇", "성능 변화", "핵심 변경", "우리 과제"),
    "readme": ("무엇", "순위 변화", "핵심", "우리 과제"),
}
NO_BENCH = "공개 벤치 수치 없음"
STOP_TOKENS = {"model", "models", "release", "released", "router", "routing", "semantic", "project", "labs", "document",
               "documents", "parse", "parsing", "parser", "core", "base", "large", "small", "mini", "nano", "compact",
               "github", "readme", "llm", "llms", "vision", "language", "technical", "report", "with", "from", "for",
               # 2026-12-09 tools(BFCL) — 'tool·agent·function' 같은 일반어가 ToolACE·Arch-Agent 행을 '같은 계열'로 잘못 붙이지 않게
               "tool", "tools", "toolkit", "toolkits", "agent", "agents", "agentic", "function", "functions", "calling",
               "calls", "bench", "benchmark", "benchmarks", "benchmarking", "learning", "server", "servers", "protocol",
               "serving", "enterprise"}


# ---------------- 텍스트 다듬기 ----------------
def md_to_text(s: str) -> str:
    """마크다운·HTML 을 읽을 글자로. 표는 셀을 ' | ' 로 이어 한 줄씩 남긴다."""
    s = re.sub(r"<!--.*?-->", " ", s or "", flags=re.S)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"<img[^>]*>", " ", s, flags=re.I)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"</t[dh]>\s*<t[dh][^>]*>", " | ", s, flags=re.I)
    s = re.sub(r"</tr\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"(?m)^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$", "", s)   # 마크다운 표 구분줄
    s = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", s)                           # 굵게 표시
    s = re.sub(r"[ \t ]+", " ", s)
    lines = []
    for ln in s.splitlines():
        ln = ln.strip()
        if ln.startswith("|") and ln.endswith("|") and len(ln) > 1:                     # 마크다운 표 줄의 양끝 |
            ln = ln[1:-1].strip()
        if ln:
            lines.append(ln)
    return "\n".join(lines)


BENCH_RE = re.compile(r"bench|eval|result|perform|accura|leaderboard|compar|speed|throughput|latency|pages?/s|"
                      r"license|omnidoc|olmocr|parsebench|teds|cdm|edit distance|apgr|routerarena|routerbench|"
                      r"mteb|beir|ndcg|vidore|miracl|"                 # 2026-12-15 임베딩·리랭커 모델 카드의 검색 벤치 절
                      r"성능|평가|비교", re.I)
SKIP_RE = re.compile(r"citation|bibtex|install|quick ?start|usage|how to use|example|prompt|acknowledg|contact|"
                     r"changelog|faq|troubleshoot|training data|limitations?$|run it|getting started|requirements|"
                     r"^python$|node\.?js|browser", re.I)


def focus_card(md: str, budget: int) -> str:
    """모델 카드에서 소개 + 벤치·비교·라이선스 절을 예산 안에서 고른다(원래 순서 유지)."""
    md = re.sub(r"\A\s*---\n.*?\n---\n", "", md or "", flags=re.S)
    parts = re.split(r"(?m)^(#{1,4} [^\n]*)$", md)
    head_txt = md_to_text(parts[0])
    secs = [(parts[i].lstrip("#").strip(), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]
    if len(head_txt) < 80 and secs and not SKIP_RE.search(secs[0][0]):   # 카드가 '# 이름' 으로 시작하면 첫 절이 소개
        t, b = secs.pop(0)
        head_txt = (head_txt + "\n" + t + "\n" + md_to_text(b)).strip()
    intro = head_txt[: min(2400, budget // 3)]
    cands = []
    for idx, (title, body) in enumerate(secs):
        if SKIP_RE.search(title) and not BENCH_RE.search(title):
            continue
        txt = md_to_text(body)
        if not txt:
            continue
        body_hits = len(BENCH_RE.findall(txt))
        if not BENCH_RE.search(title) and body_hits < 3:      # 제목이 벤치·비교·라이선스가 아니면 본문에 근거가 충분할 때만
            continue
        hits = len(BENCH_RE.findall(title)) * 4 + min(6, body_hits)
        cands.append((hits, idx, title, txt[:3200]))
    left = budget - len(intro)
    chosen = []
    for hits, idx, title, txt in sorted(cands, key=lambda x: (-x[0], x[1])):
        need = len(title) + len(txt) + 8
        if need > left:
            if left > 600:
                chosen.append((idx, title, txt[: left - len(title) - 8]))
                left = 0
            continue
        chosen.append((idx, title, txt))
        left -= need
    out = [intro] + [f"## {t}\n{x}" for _, t, x in sorted(chosen)]
    return "\n".join(x for x in out if x).strip()


def parse_json_obj(text: str) -> dict:
    t = (text or "").strip()
    t = re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", t)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("JSON 객체 없음")
    obj = json.loads(t[a: b + 1])
    if not isinstance(obj, dict):
        raise ValueError("JSON 객체가 아님")
    return obj


# ---------------- 수치 검증 ----------------
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?")


def numbers(text: str) -> list[str]:
    out = []
    for m in NUM_RE.finditer(text or ""):
        n = m.group(0).lstrip("+-").replace(",", "")
        if n:
            out.append(n)
    return out


def number_pool(*texts: str) -> set:
    pool = set()
    for t in texts:
        for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", t or ""):
            pool.add(m.group(0).replace(",", ""))
    return pool


def supported(n: str, pool: set) -> bool:
    if n in pool:
        return True
    if "." not in n:
        return len(n) <= 1                    # 한 자리 정수(순위·개수)는 어디에나 있어 검증 의미가 없다
    d = len(n.split(".")[1])
    try:
        v = float(n)
    except ValueError:
        return False
    for p in pool:
        if "." in p and len(p.split(".")[1]) > d:
            try:
                if round(float(p), d) == v:
                    return True               # 근거 값의 반올림은 허용(85.24 → 85.2)
            except ValueError:
                pass
    return False


def verify(summary: dict, pool: set) -> list[tuple[str, list]]:
    """근거에 없는 숫자가 든 필드는 비운다. 비운 (필드, 숫자들) 목록을 돌려준다."""
    removed = []
    for k in FIELDS:
        bad = [n for n in numbers(summary.get(k, "")) if not supported(n, pool)]
        if bad:
            removed.append((k, bad))
            summary[k] = NO_BENCH if k == "perf" else ""
    return removed


# ---------------- 기준표(공식 리더보드) ----------------
class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.cur, self.row, self.cell, self.cap, self.in_cap = [], None, None, None, "", False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.cur = {"caption": "", "rows": []}
        elif tag == "caption":
            self.in_cap = True
        elif tag == "tr" and self.cur is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = ""

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(re.sub(r"\s+", " ", self.cell).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.cur["rows"].append(self.row)
            self.row = None
        elif tag == "caption":
            self.in_cap = False
        elif tag == "table" and self.cur is not None:
            self.tables.append(self.cur)
            self.cur = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data
        if self.in_cap and self.cur is not None:
            self.cur["caption"] += data


def _num(s: str):
    m = re.search(r"-?\d+(?:\.\d+)?", (s or "").replace(",", ""))
    return float(m.group(0)) if m else None


def _updated(md: str) -> str:
    m = re.search(r"\[(20\d\d)/(\d\d)/(\d\d)\]", md or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def parse_omnidocbench(md: str) -> dict | None:
    """OmniDocBench README 의 end-to-end 종합 표(Overall↑ 열이 있는 첫 표)."""
    start = re.search(r"(?m)^#{2,4}\s*End-to-End Evaluation\s*$", md or "")
    p = _Tables()
    p.feed((md or "")[start.start():] if start else (md or ""))
    for t in p.tables:
        if not t["rows"]:
            continue
        head = [h.lower() for h in t["rows"][0]]
        col = {}
        for i, h in enumerate(head):
            key = ("overall" if "overall" in h else "text_edit" if h.startswith("text") else
                   "formula" if h.startswith("formula") else "table_teds" if h.startswith("table") and "teds-s" not in h
                   else "read_order" if h.startswith("read") else "name" if "model" in h else
                   "method" if "method" in h else "size" if h.startswith("size") else None)
            if key and key not in col:
                col[key] = i
        if "overall" not in col or "name" not in col:
            continue
        rows = []
        for r in t["rows"][1:]:
            if len(r) <= col["overall"]:
                continue
            ov = _num(r[col["overall"]])
            if ov is None:
                continue
            g = lambda k: r[col[k]] if k in col and col[k] < len(r) else ""   # noqa: E731
            rows.append({"name": g("name"), "method": g("method"), "size": g("size"), "overall": g("overall"),
                         "text_edit": g("text_edit"), "formula": g("formula"), "table_teds": g("table_teds"),
                         "read_order": g("read_order"), "_v": ov})
        if not rows:
            continue
        rows.sort(key=lambda x: -x["_v"])
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        ver = re.search(r"\((v[\d.]+[^)]*)\)", t["caption"])
        return {"title": "OmniDocBench", "version": ver.group(1) if ver else "", "updated": _updated(md),
                "metric": "Overall", "rows": rows}
    return None


def _strip_md_cell(s: str) -> str:
    s = re.sub(r"\[\[[^\]]*\]\]\([^)]*\)", "", s)                  # [[Code]](..) 같은 덧붙은 링크
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = s.replace("&nbsp;", " ").replace("\\*", "*").replace("\\_", "_")
    s = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", s)    # 🥇👤💼🎓 등
    return re.sub(r"\s+", " ", s).strip()


def parse_routerarena(md: str) -> dict | None:
    lines = (md or "").splitlines()
    try:
        h = next(i for i, ln in enumerate(lines) if ln.strip().startswith("|") and "Router" in ln and "Rank" in ln)
    except StopIteration:
        return None
    head = [c.strip().lower() for c in lines[h].strip().strip("|").split("|")]

    def ci(*names):
        return next((i for i, c in enumerate(head) if any(c.startswith(n) for n in names)), None)

    idx = {"rank": ci("rank"), "name": ci("router"), "aff": ci("affiliation"), "arena": ci("acc-cost"),
           "acc": ci("accuracy"), "cost": ci("cost/1k"), "lat": ci("latency"), "robust": ci("robust")}
    rows = []
    for ln in lines[h + 2:]:
        if not ln.strip().startswith("|"):
            break
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        g = lambda k: _strip_md_cell(c[idx[k]]) if idx[k] is not None and idx[k] < len(c) else ""   # noqa: E731
        raw_rank = c[idx["rank"]] if idx["rank"] is not None and idx["rank"] < len(c) else ""
        rank = {"🥇": 1, "🥈": 2, "🥉": 3}.get(raw_rank.strip()) or (int(_num(raw_rank)) if _num(raw_rank) else None)
        if not g("name") or _num(g("arena")) is None:
            continue
        rows.append({"rank": rank, "name": g("name"), "aff": g("aff"), "arena": g("arena"), "acc": g("acc"),
                     "cost": g("cost"), "lat": g("lat"), "robust": g("robust"), "_v": _num(g("arena"))})
    if not rows:
        return None
    rows.sort(key=lambda r: (r["rank"] or 999, -r["_v"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = r["rank"] or i
    return {"title": "RouterArena", "version": "", "updated": "", "metric": "Acc-Cost Arena", "rows": rows}


def parse_bfcl(text: str) -> dict | None:
    """BFCL(Berkeley Function Calling Leaderboard) 공식 표 data_overall.csv — 2026-12-09 '특화 툴'(tools) 주제 기준표.
    툴 콜링 정확도(Overall·Multi Turn·Live·Non-Live)와 라이선스를 함께 남긴다. 갱신일은 reference.updated_url 에서 읽는다."""
    try:
        src = list(csv.DictReader(io.StringIO((text or "").lstrip("﻿"))))
    except csv.Error:
        return None
    rows = []
    for r in src:
        g = lambda k: re.sub(r"\s+", " ", str(r.get(k) or "")).strip()   # noqa: E731
        ov = _num(g("Overall Acc"))
        if not g("Model") or ov is None:
            continue
        rank = _num(g("Rank"))
        rows.append({"rank": int(rank) if rank else None, "name": g("Model"), "overall": g("Overall Acc"),
                     "multi_turn": g("Multi Turn Acc"), "live": g("Live Acc"), "nonlive": g("Non-Live AST Acc"),
                     "org": g("Organization"), "license": g("License"), "_v": ov})
    if not rows:
        return None
    rows.sort(key=lambda x: (x["rank"] or 999, -x["_v"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = r["rank"] or i
    return {"title": "BFCL", "version": "", "updated": "", "metric": "Overall Acc", "rows": rows}


PARSERS = {"omnidocbench": parse_omnidocbench, "routerarena": parse_routerarena, "bfcl": parse_bfcl}
UPDATED_RE = re.compile(r"Last Updated:\s*(?:<[^>]*>\s*)*(20\d\d-\d\d-\d\d)", re.I)


def load_reference(topic: dict, http, out=print) -> dict | None:
    ref = topic.get("reference")
    if not ref:
        return None
    try:
        md = http.get(ref["url"]).decode("utf-8", "replace")
        res = PARSERS[ref["kind"]](md)
        if res:
            res["top"] = ref.get("top", 10)
            if ref.get("updated_url") and not res.get("updated"):     # 표와 갱신일이 다른 곳에 있는 기준표(BFCL)
                try:
                    m = UPDATED_RE.search(http.get(ref["updated_url"]).decode("utf-8", "replace"))
                    res["updated"] = m.group(1) if m else ""
                except Exception:  # noqa: BLE001 — 갱신일만 못 읽으면 표는 그대로 쓴다
                    pass
        else:
            out(f"[기준표] {ref['kind']} 표를 찾지 못함")
        return res
    except Exception as e:  # noqa: BLE001
        out(f"[기준표] {ref.get('kind')} 읽기 실패: {e}")
        return None


def ref_line(r: dict, kind: str) -> str:
    if kind == "BFCL":
        extra = " · ".join(x for x in (f"Multi Turn {r['multi_turn']}" if r.get("multi_turn") else "",
                                       f"Live {r['live']}" if r.get("live") else "",
                                       f"Non-Live {r['nonlive']}" if r.get("nonlive") else "",
                                       f"라이선스 {r['license']}" if r.get("license") else "") if x)
        return (f"{r['rank']}. {r['name']}" + (f" ({r['org']})" if r.get("org") else "") + f" Overall Acc {r['overall']}"
                + (f" · {extra}" if extra else ""))
    if kind == "RouterArena":
        extra = " · ".join(x for x in (f"Accuracy {r['acc']}" if r.get("acc") else "",
                                       f"Cost/1K {r['cost']}" if r.get("cost") else "",
                                       f"Latency {r['lat']}" if r.get("lat") not in ("", "—") else "",
                                       f"Robustness {r['robust']}" if r.get("robust") not in ("", "—") else "") if x)
        return f"{r['rank']}. {r['name']} ({r['aff']}) Acc-Cost Arena {r['arena']}" + (f" · {extra}" if extra else "")
    size = ", ".join(x for x in (r.get("size"), r.get("method")) if x)
    return (f"{r['rank']}. {r['name']}" + (f" ({size})" if size else "") + f" Overall {r['overall']}"
            + "".join(f" · {lab} {r[k]}" for k, lab in (("text_edit", "TextEdit↓"), ("formula", "FormulaCDM"),
                                                       ("table_teds", "TableTEDS"), ("read_order", "ReadOrderEdit↓"))
                      if r.get(k)))


def item_tokens(title: str) -> set:
    toks = {t.lower() for t in re.split(r"[^A-Za-z0-9]+", title or "") if len(t) >= 4 and not t.isdigit()}
    return {t for t in toks if t not in STOP_TOKENS}


def reference_block(ref: dict | None, title: str) -> str:
    if not ref:
        return ""
    top = ref.get("top", 10)
    rows = ref["rows"]
    head = f"{ref['title']}" + (f" {ref['version']}" if ref.get("version") else "") + " 공식 리더보드" + \
        (f"({ref['updated']} 갱신)" if ref.get("updated") else "") + f", {ref['metric']} 순, 전체 {len(rows)}개"
    lines = [f"[기준표] {head}"] + [ref_line(r, ref["title"]) for r in rows[:top]]
    toks = item_tokens(title)
    rel = [r for r in rows[top:] if any(t in re.sub(r"[^a-z0-9]", "", r["name"].lower()) for t in toks)]
    if rel:
        lines.append("[기준표 중 이 항목과 같은 계열]")
        lines += [ref_line(r, ref["title"]) for r in rel[:4]]
    elif toks and not any(any(t in re.sub(r"[^a-z0-9]", "", r["name"].lower()) for t in toks) for r in rows[:top]):
        lines.append("(이 항목은 기준표에 아직 없음)")
    return "\n".join(lines)


def ref_headline(ref: dict | None) -> str:
    if not ref or not ref.get("rows"):
        return ""
    r = ref["rows"][0]
    val = r.get("arena") if ref["title"] == "RouterArena" else r.get("overall")
    upd = ""
    if ref.get("updated"):
        y, m, d = ref["updated"].split("-")
        upd = f" ({m}/{d} 갱신)"
    ver = f" {ref['version']}" if ref.get("version") else ""
    return f"기준표: {ref['title']}{ver} 1위 {r['name']} {ref['metric']} {val}{upd}"


# ---------------- 원문 모으기 ----------------
def gather_evidence(it, http, budget: int) -> str:
    """항목 종류별 원문. 실패한 부분은 건너뛰고 있는 것만 돌려준다."""
    parts = []
    if it.kind == "model":
        try:
            card = http.get(f"{HF}/{it.title}/raw/main/README.md").decode("utf-8", "replace")
            parts.append("[모델 카드 발췌]\n" + focus_card(card, budget))
        except Exception:  # noqa: BLE001
            parts.append("[모델 카드 없음]")
        for aid in (it.extra.get("arxiv") or [])[:1]:
            try:
                d = http.get_json(f"{HF}/api/papers/{aid}")
                if d.get("summary"):
                    parts.append(f"[연결된 논문 {aid} 초록]\n" + re.sub(r"\s+", " ", d["summary"])[:1800])
            except Exception:  # noqa: BLE001
                pass
    elif it.kind == "paper":
        parts.append("[초록]\n" + (it.extra.get("abstract") or "(초록 없음)")[:3000])
    elif it.kind in ("release", "pr"):
        body = md_to_text(it.extra.get("body") or "")
        label = "릴리스 노트" if it.kind == "release" else "PR 본문"
        parts.append(f"[{label}]\n" + (body[:budget] if body else "(본문 없음)"))
        if it.kind == "release" and it.extra.get("repo"):
            lic = repo_license(http, it.extra["repo"])
            if lic:
                parts.append(lic)
    elif it.kind == "readme":
        repo, sha = it.extra.get("repo"), it.extra.get("sha")
        try:
            d = http.get_json(f"{GH_API}/repos/{repo}/commits/{sha}")
            patch = "\n".join(f.get("patch") or "" for f in d.get("files", []) if f.get("filename", "").lower() == "readme.md")
            changed = [ln for ln in patch.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
            txt = md_to_text("\n".join(ln[1:] if ln[:1] == "+" else "(삭제) " + ln[1:] for ln in changed))
            parts.append("[README 변경분 — '(삭제)' 표시 외에는 추가된 줄]\n" + (txt[:budget] or "(표 변경 없음)"))
        except Exception:  # noqa: BLE001
            parts.append("[변경분을 읽지 못함]")
    return "\n".join(parts)


PERMISSIVE_SPDX = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0"}


def repo_license(http, repo: str) -> str:
    """저장소 라이선스. 흔한 허용 라이선스는 이름만, 그 밖(맞춤·AGPL 등)은 앞부분 발췌 — 상업 이용 조건을 보려고."""
    try:
        d = http.get_json(f"{GH_API}/repos/{repo}/license")
        spdx = ((d.get("license") or {}).get("spdx_id") or "").strip()
        if spdx in PERMISSIVE_SPDX:
            return f"[저장소 라이선스] {spdx}"
        txt = base64.b64decode(d.get("content") or "").decode("utf-8", "replace")
        return f"[저장소 라이선스 {spdx or '맞춤'} 발췌]\n" + md_to_text(txt)[:1400]
    except Exception:  # noqa: BLE001
        return ""


# ---------------- 요약 규칙 ----------------
RULES = """너는 매일 아침 {topic} 신기술 소식을 골라 정리하는 기술 레이더 편집자다. 독자는 이 분야를 잘 아는 그룹장이고 휴대폰으로 항목당 10초 안에 읽는다.
1. 숫자는 그 항목의 evidence 와 reference 에 적힌 것만 그대로 옮긴다. 근거에 없는 숫자를 만들거나 차이·비율을 계산하지 않는다. 비교는 "A 85.24 vs B 78.50"처럼 두 값을 나란히 쓴다.
2. 원문(모델 카드·논문·릴리스 노트)이 스스로 밝힌 수치 뒤에는 "(자체 발표)", reference(공식 리더보드)에서 가져온 수치 뒤에는 "(공식 리더보드)"를 붙인다.
3. perf: 같은 벤치가 reference 에 있으면 기준표 1위·상위권과 비교한다. 다른 벤치뿐이면 원문이 비교한 가장 강한 상대와의 수치를 쓴다. 벤치 수치가 없으면 "{no_bench}"이라고만 쓴다.
4. 릴리스·PR이면 perf에 이전 버전 대비 정확도·속도 변화(수치가 있으면), diff에 새로 지원하는 모델·기능을 쓴다. 리더보드 갱신이면 perf에 새로 오른 모델과 순위·점수를 쓴다.
5. what: 무엇인지(누가 만든, 어떤 구조·크기, 입력→출력). diff: 기존 대표 모델·도구와 다른 핵심 기능 1~2개.
6. for_us: 우리 과제(아래 focus) 관점의 시사점 한 문장 — 라이선스(매출·규모 제한이 있으면 대기업은 쓸 수 없다고 본다)·한국어·서빙 방식 같은 실제 제약을 포함. 관련이 없으면 빈 문자열.
7. 각 필드는 한국어 한 문장, 90자 이내. 모델·벤치·기술 이름은 영어 그대로 쓰고 홍보성 표현은 뺀다.
8. importance: 5=SOTA 경신·근접(기준표 상위 3위권 또는 그에 준하는 자체 발표)이거나 우리 과제에 바로 쓸 수 있음 / 4=의미 있는 성능 향상·새 모델 지원·큰 속도 개선 / 3=참고할 만한 새 기능·방법 / 2=소규모 개선·버그 수정·문서·의존성 변경 / 1=주제와 무관·파생본·중복.
9. drop_reason: importance가 2 이하일 때 제외 사유를 15자 이내로(예: "버그 수정 위주", "웹 HTML 추출용"). 3 이상이면 빈 문자열."""


def item_header(it) -> str:
    facts = " · ".join(str(f) for f in it.facts)
    extra = ""
    if it.kind == "model":
        base = [t.split(":", 1)[1] for t in it.extra.get("tags", []) if t.startswith("base_model:") and t.count(":") == 1]
        if base:
            extra = f" | base_model: {base[0]}"
        if it.extra.get("pipeline"):
            extra += f" | pipeline: {it.extra['pipeline']}"
    return f"종류: {KIND_KO.get(it.kind, it.kind)} | 이름: {it.title} | 정보: {facts}{extra} | 링크: {it.url}"


# ---------------- 받은편지함(inbox) ↔ 항목 ----------------
KEEP_EXTRA = ("repo", "arxiv", "tags", "pipeline", "sha", "published")


def item_to_dict(it) -> dict:
    return {"id": it.id, "topic": it.topic, "kind": it.kind, "title": it.title, "url": it.url,
            "when": it.when.isoformat(), "score": it.score, "facts": list(it.facts),
            "extra": {k: v for k, v in (it.extra or {}).items() if k in KEEP_EXTRA}}


def item_from_dict(d: dict):
    from datetime import datetime
    from types import SimpleNamespace
    return SimpleNamespace(id=d["id"], topic=d["topic"], kind=d["kind"], title=d["title"], url=d["url"],
                           when=datetime.fromisoformat(d["when"]), score=d.get("score", 0), facts=list(d.get("facts", [])),
                           extra=dict(d.get("extra", {})))


def make_inbox_topic(topic: dict, items: list, http, ref: dict | None, cfg: dict) -> dict:
    """주제 하나의 요약 재료. 같은 저장소 잇단 릴리스는 최신 하나로 묶고(이전 노트는 근거에 덧붙임), 상한 밖은 다음 날로."""
    b = cfg.get("brief", {})
    heads, covered = group_releases(items)
    cands = sorted(heads, key=lambda i: (KIND_ORDER.get(i.kind, 9), -i.score, -i.when.timestamp()))
    cap = int(b.get("max_items_per_topic", 12))
    # 주제별 선택 설정 reserve_non_paper(2026-12-09, swarm): 논문이 상한을 다 채우는 주제에서도 릴리스·PR·리더보드 갱신이
    # 매일 밀려 이틀 뒤 접히지 않게 그만큼 자리를 남긴다. 없으면(기본 0) 예전과 같다.
    reserve = min(cap, int(topic.get("reserve_non_paper", 0) or 0))
    if reserve:
        lead = [i for i in cands if i.kind in ("model", "paper")]
        rest = [i for i in cands if i.kind not in ("model", "paper")]
        n_rest = min(len(rest), max(reserve, cap - len(lead)))
        keep = {i.id for i in lead[:cap - n_rest] + rest[:n_rest]}
        cands = [i for i in cands if i.id in keep] + [i for i in cands if i.id not in keep]
    entries = []
    for it in cands[:cap]:
        entries.append({"item": item_to_dict(it), "header": item_header(it),
                        "evidence": gather_evidence(it, http, int(b.get("evidence_chars", 9000))),
                        "reference": reference_block(ref, it.title)})
    return {"id": topic["id"], "title": topic["title"], "focus": topic.get("focus", ""),
            "rules": RULES.format(topic=topic["title"], no_bench=NO_BENCH),
            "reference_headline": ref_headline(ref), "n_candidates": len(items), "items": entries,
            "covered": [item_to_dict(i) for i in covered], "over_cap": [item_to_dict(i) for i in cands[cap:]]}


def entry_pool(e: dict) -> set:
    return number_pool(e.get("evidence", ""), e.get("reference", ""), e.get("header", ""))


def normalize(raw: dict) -> dict:
    try:
        imp = int(raw.get("importance", 0))
    except (TypeError, ValueError):
        imp = 0
    s = {"importance": max(1, min(5, imp or 1))}
    for k in FIELDS + ("drop_reason",):
        v = raw.get(k, "")
        s[k] = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:160]
    return s


def check_briefs(inbox: dict, briefs: dict, max_len: int = 110) -> list[str]:
    """예약 Claude 작업이 push 하기 전에 돌리는 점검. 문제가 없으면 빈 목록."""
    probs = []
    if not inbox:
        return ["inbox.json 없음"]
    if not briefs or briefs.get("date") != inbox.get("date"):
        probs.append(f"briefs.json 의 date({(briefs or {}).get('date')})가 inbox 날짜({inbox.get('date')})와 다름")
    got = (briefs or {}).get("items") or {}
    known = set()
    for t in inbox.get("topics", []):
        for e in t.get("items", []):
            iid = e["item"]["id"]
            known.add(iid)
            raw = got.get(iid)
            if raw is None:
                probs.append(f"{iid}: 요약 없음")
                continue
            try:
                imp = int(raw.get("importance"))
            except (TypeError, ValueError):
                imp = 0
            if not 1 <= imp <= 5:
                probs.append(f"{iid}: importance 는 1~5 정수")
            if imp >= 3 and not str(raw.get("what") or "").strip():
                probs.append(f"{iid}: what 비어 있음")
            if imp >= 3 and not str(raw.get("perf") or "").strip():
                probs.append(f"{iid}: perf 비어 있음(수치가 없으면 '{NO_BENCH}')")
            if 1 <= imp <= 2 and not str(raw.get("drop_reason") or "").strip():
                probs.append(f"{iid}: importance {imp} 인데 drop_reason 없음")
            pool = entry_pool(e)
            for k in FIELDS:
                v = str(raw.get(k) or "")
                if len(v) > max_len:
                    probs.append(f"{iid}: {k} {len(v)}자 — {max_len}자 이내로")
                bad = [n for n in numbers(v) if not supported(n, pool)]
                if bad:
                    probs.append(f"{iid}: {k} 의 숫자 {bad} 가 근거에 없음")
    for iid in got:
        if iid not in known:
            probs.append(f"{iid}: inbox 에 없는 항목")
    return probs


def apply_briefs(inbox_topic: dict, brief_items: dict, cfg: dict, out=print) -> "Brief":
    """inbox 의 한 주제 + 요약 → 선별 결과. 근거에 없는 숫자가 든 필드는 여기서도 다시 지운다."""
    min_imp = int(cfg.get("brief", {}).get("min_importance", 3))
    res = Brief(covered=[item_from_dict(d) for d in inbox_topic.get("covered", [])],
                skipped=[item_from_dict(d) for d in inbox_topic.get("over_cap", [])])
    for e in inbox_topic.get("items", []):
        it = item_from_dict(e["item"])
        raw = (brief_items or {}).get(it.id)
        if raw is None:
            res.failed.append(it)
            continue
        s = normalize(raw)
        for k, bad in verify(s, entry_pool(e)):
            out(f"[검증] 근거에 없는 수치 {bad} → '{k}' 지움: {it.title}")
        if s["importance"] >= min_imp:
            res.kept.append((it, s))
        else:
            res.dropped.append((it, s.get("drop_reason") or "중요도 낮음"))
    res.kept.sort(key=lambda x: (-x[1]["importance"], KIND_ORDER.get(x[0].kind, 9), -x[0].score))
    return res


# ---------------- 선별 ----------------
@dataclass
class Brief:
    kept: list = field(default_factory=list)      # [(Item, summary)] 중요도 순
    dropped: list = field(default_factory=list)   # [(Item, 사유)]
    failed: list = field(default_factory=list)    # [Item] 요약 실패 → 다음 실행에서 다시
    skipped: list = field(default_factory=list)   # [Item] 호출 상한 밖 → 다음 실행에서 다시
    covered: list = field(default_factory=list)   # [Item] 같은 저장소의 이전 릴리스 등, 대표 항목에 묶임
    errors: list = field(default_factory=list)

    def judged_ids(self) -> list:
        return [i.id for i, _ in self.kept] + [i.id for i, _ in self.dropped] + [i.id for i in self.covered]


def group_releases(items: list) -> tuple[list, list]:
    """같은 저장소의 잇단 릴리스는 최신 하나로(Docling 은 거의 매일 낸다). 나머지는 대표에 묶인다."""
    heads, covered, by_repo = [], [], {}
    for it in items:
        if it.kind == "release":
            by_repo.setdefault(it.extra.get("repo") or it.title.split(" ")[0], []).append(it)
        else:
            heads.append(it)
    for rows in by_repo.values():
        rows.sort(key=lambda i: -i.when.timestamp())
        top = rows[0]
        if len(rows) > 1:
            top.facts = top.facts + [f"+이전 {len(rows) - 1}개"]
            notes = [md_to_text(r.extra.get("body") or "")[:1500] for r in rows[1:4]]
            if any(notes):
                top.extra["body"] = (top.extra.get("body") or "") + "\n\n[같은 기간 이전 릴리스 노트]\n" + "\n".join(notes)
        heads.append(top)
        covered += rows[1:]
    return heads, covered


# ---------------- 메시지 ----------------
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def display_name(it) -> str:
    if it.kind == "release":
        return it.title.split("/", 1)[-1]
    if it.kind == "readme":
        return it.title.split(" README", 1)[0] + " 리더보드 갱신"
    return it.title


def links(it) -> list[tuple[str, str]]:
    out = []
    if it.kind == "model":
        out.append(("모델", it.url))
        for aid in (it.extra.get("arxiv") or [])[:1]:
            out.append(("논문", f"https://arxiv.org/abs/{aid}"))
    elif it.kind == "paper":
        out.append(("논문", it.url))
    elif it.kind == "release":
        out.append(("릴리스 노트", it.url))
    elif it.kind == "pr":
        out.append(("PR", it.url))
    elif it.kind == "readme":
        out.append(("변경 내역", it.url))
    return out


DATE_FACT = re.compile(r"^\d{1,2}/\d{1,2}$")


def pub_date(it) -> str:
    """발표일(KST, MM/DD) — 2026-12-04 영길님 지적 "발표날짜를 꼭 표시해줘". 모든 항목 머리줄 맨 앞에 붙인다.
    논문=arXiv 게재 · 릴리스=공개 · PR=등록 · 리더보드=커밋 시각(모두 when). 모델은 본 모델이 공개된 시각
    (extra.published — 변형이 늦게 올라온 계열도 본 모델 날짜로), 없으면 when."""
    t = it.when
    p = (it.extra or {}).get("published")
    if p:
        try:
            t = datetime.fromisoformat(str(p))
        except ValueError:
            pass
    return t.astimezone(KST).strftime("%m/%d")


def item_block(n: int, it, s: dict) -> list[str]:
    facts = [f"발표 {pub_date(it)}"] + [str(f) for f in it.facts
                                       if not str(f).startswith("논문 ") and not DATE_FACT.match(str(f))]
    mark = "[주목] " if s["importance"] >= 5 else ""
    head = f"<b>{n}. {esc(mark)}{esc(display_name(it))}</b> · " + esc(" · ".join(facts))
    lines = [head]
    for k, lab in zip(FIELDS, LABELS.get(it.kind, LABELS["model"])):
        if s.get(k):
            lines.append(f"{esc(lab)} — {esc(s[k])}")
    lines.append(" · ".join(f'<a href="{esc(u)}">{esc(t)}</a>' for t, u in links(it)))
    return lines


def build_brief(topic: dict, br: Brief, n_cand: int, ref: dict | None, now, note: str = "", first: bool = False,
                limit: int = 3800) -> str:
    wd = "월화수목금토일"
    kept = list(br.kept)
    over = []
    while True:
        lines = [f"<b>{esc(topic['title'])} 신기술</b> · {now:%m/%d}({wd[now.weekday()]})"]
        if first:
            lines.append("첫 알림이에요 — 최근 며칠 치 소식으로 연결을 확인해요.")
        lines.append(f"후보 {n_cand}건 중 {len(kept)}건 선별")
        hl = ref if isinstance(ref, str) else ref_headline(ref)      # 발송 단계는 inbox 에 남긴 기준표 한 줄을 쓴다
        if hl:
            lines.append(esc(hl))
        for n, (it, s) in enumerate(kept, 1):
            lines += [""] + item_block(n, it, s)
        tail = []
        drops = [(i, r) for i, r in br.dropped] + [(i, "중요도 낮아 생략") for i, _ in over]
        if drops:
            shown = " · ".join(f"{clip(display_name(i).split('/', 1)[-1], 38)}({clip(r, 18)})" for i, r in drops[:4])
            more = f" 외 {len(drops) - 4}건" if len(drops) > 4 else ""
            tail.append(f"제외 {len(drops)}건: {shown}{more}")
        pend = len(br.failed) + len(br.skipped)
        if pend:
            tail.append(f"요약 보류 {pend}건 — 다음 실행에서 다시 살펴요")
        if note:
            tail.append(note)
        if tail:
            lines += [""] + [esc(t) for t in tail]
        text = "\n".join(lines)
        if len(re.sub(r"<[^>]+>", "", text)) <= limit or len(kept) <= 1:
            return text
        over.insert(0, kept.pop())


def clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ---------------- 주간 요약 (2026-12-14 영길님 요청) ----------------
# "지금처럼 매일 발행하는거에 더해서, 매주 월요일에는 직전 한주 요약해서 가장 중요한 정보들만 모아서 다시 한번 보내줘"
#   · 보관: 일일 send 가 실제로 보낸 항목(중요도 3 이상)과 그 검증된 요약을 data/archive.json 에 쌓는다(send 만 쓴다).
#   · 선별: 월요일 예약 Claude 작업이 지난주(월~일) 보관분에서 핵심을 골라 data/weekly.json(picks·주제별 한 줄)을 쓴다.
#   · 발송: weekly 모드가 다시 검증해 보낸다. weekly.json 이 없거나 틀리면 중요도 순 기본 선별 — 요약은 일일 문장 그대로라
#     선별·정제 없는 목록이 되지 않는다. 결과는 data/weekly_latest.json 에만 쓴다(state.json 은 일일 흐름 몫).
ARCHIVE_EXTRA = ("repo", "arxiv", "published")
WEEKLY_DEFAULTS = {"max_picks": 10, "max_per_topic": 3, "min_importance": 4, "archive_keep_days": 21}
WD_KO = "월화수목금토일"


def weekly_cfg(cfg: dict) -> dict:
    return {**WEEKLY_DEFAULTS, **(cfg.get("weekly") or {})}


def archive_entry(day: str, topic_id: str, it, s: dict) -> dict:
    """발송한 항목 하나 → 보관 행. 메시지를 다시 만들 수 있을 만큼만(태그·본문은 뺀다)."""
    d = item_to_dict(it)
    d["extra"] = {k: v for k, v in d["extra"].items() if k in ARCHIVE_EXTRA}
    return {"date": day, "topic": topic_id, "item": d, "s": {k: s.get(k, "") for k in ("importance",) + FIELDS}}


def archive_add(archive: dict | None, entries: list, keep_after: str) -> dict:
    """같은 항목 id 는 하나만(나중 것) 남기고 keep_after(YYYY-MM-DD) 이전 행은 접는다."""
    by_id = {e["item"]["id"]: e for e in (archive or {}).get("items", [])}
    for e in entries:
        by_id[e["item"]["id"]] = e
    items = sorted((e for e in by_id.values() if e.get("date", "") >= keep_after),
                   key=lambda e: (e["date"], e["topic"], e["item"]["id"]))
    return {"version": 1, "items": items}


def last_week(now) -> tuple[str, str]:
    """now(KST)가 속한 주의 바로 앞 주(월~일). 월요일에 돌면 지난 월~일이고, 그 주 안에서 다시 돌아도 같은 주다."""
    d = now.astimezone(KST).date()
    start = d - timedelta(days=d.weekday() + 7)
    return start.isoformat(), (start + timedelta(days=6)).isoformat()


def week_label(start: str, end: str) -> str:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    return f"{s:%m/%d}({WD_KO[s.weekday()]})~{e:%m/%d}({WD_KO[e.weekday()]})"


def weekly_candidates(archive: dict | None, start: str, end: str) -> list:
    return [e for e in (archive or {}).get("items", []) if start <= e.get("date", "") <= end]


def _imp(e) -> int:
    try:
        return int(e["s"].get("importance", 0))
    except (TypeError, ValueError):
        return 0


def _topic_idx(order: list, tid: str) -> int:
    return order.index(tid) if tid in order else len(order)


def _cap(entries: list, wc: dict, out=None) -> list:
    """앞에서부터 주제당·전체 상한까지만."""
    kept, per = [], Counter()
    for e in entries:
        if len(kept) >= int(wc["max_picks"]) or per[e["topic"]] >= int(wc["max_per_topic"]):
            if out:
                out(f"[주간] 상한 밖이라 뺌: {e['item']['id']}")
            continue
        kept.append(e)
        per[e["topic"]] += 1
    return kept


def default_picks(cands: list, wc: dict, order: list) -> list:
    """weekly.json 이 없을 때의 기본 선별 — 중요도 4 이상을 중요도·주제·종류 순으로, 없으면 상위 3건."""
    rank = sorted(cands, key=lambda e: (-_imp(e), _topic_idx(order, e["topic"]),
                                        KIND_ORDER.get(e["item"].get("kind"), 9), e.get("date", "")))
    strong = [e for e in rank if _imp(e) >= int(wc["min_importance"])]
    return _cap(strong or rank[:3], wc)


def pick_pool(entries: list) -> set:
    """주간 한 줄에 쓸 수 있는 숫자 — 고른 항목의 이름·정보·요약(이미 근거로 검증된 문장)에 있는 것만."""
    texts = []
    for e in entries:
        texts += [e["item"].get("title", ""), " ".join(str(f) for f in e["item"].get("facts", []))]
        texts += [str(e["s"].get(k, "")) for k in FIELDS]
    return number_pool(*texts)


def check_weekly(cands: list, weekly: dict | None, start: str, wc: dict, max_len: int = 110) -> list[str]:
    """예약 Claude 작업이 push 하기 전에 돌리는 주간 선별 점검. 문제가 없으면 빈 목록."""
    if not cands:
        return []
    if not weekly:
        return ["weekly.json 없음"]
    probs = []
    if weekly.get("week") != start:
        probs.append(f"week({weekly.get('week')})가 지난주 월요일({start})과 다름")
    by_id = {e["item"]["id"]: e for e in cands}
    picks = weekly.get("picks") if isinstance(weekly.get("picks"), list) else []
    if not picks:
        probs.append("picks 가 비어 있음")
    for p in picks:
        if p not in by_id:
            probs.append(f"{p}: 지난주 발송분에 없는 항목")
    if len(set(picks)) != len(picks):
        probs.append("picks 에 같은 항목이 두 번 있음")
    valid = [by_id[p] for p in dict.fromkeys(picks) if p in by_id]
    if len(valid) > int(wc["max_picks"]):
        probs.append(f"picks {len(valid)}건 — {wc['max_picks']}건 이내로")
    for tid, n in Counter(e["topic"] for e in valid).items():
        if n > int(wc["max_per_topic"]):
            probs.append(f"{tid}: {n}건 — 주제당 {wc['max_per_topic']}건 이내로")
    summary = weekly.get("summary") or {}
    if not isinstance(summary, dict):
        return probs + ["summary 는 {주제 id: 한 문장} 형식"]
    for tid, line in summary.items():
        tp = [e for e in valid if e["topic"] == tid]
        if not tp:
            probs.append(f"summary.{tid}: picks 에 이 주제 항목이 없음")
            continue
        line = str(line or "")
        if len(line) > max_len:
            probs.append(f"summary.{tid} {len(line)}자 — {max_len}자 이내로")
        bad = [n for n in numbers(line) if not supported(n, pick_pool(tp))]
        if bad:
            probs.append(f"summary.{tid} 의 숫자 {bad} 가 고른 항목의 요약에 없음")
    return probs


def apply_weekly(cands: list, weekly: dict | None, start: str, wc: dict, order: list, out=print):
    """weekly.json → (picks, summary, by). 틀린 항목·상한 밖은 빼고, 남는 게 없으면 기본 선별.
    주제 순서(settings)로 묶되 주제 안에서는 picks 순서를 지킨다. 근거 없는 숫자가 든 한 줄은 지운다."""
    by_id = {e["item"]["id"]: e for e in cands}
    picks, summary, by = [], {}, "auto"
    if weekly and weekly.get("week") == start:
        for pid in dict.fromkeys(weekly.get("picks") or []):
            if pid in by_id:
                picks.append(by_id[pid])
            else:
                out(f"[주간] 지난주 발송분에 없는 항목이라 뺌: {pid}")
        picks = _cap(picks, wc, out)
        if picks:
            by = str(weekly.get("by") or "claude")
            summary = weekly.get("summary") if isinstance(weekly.get("summary"), dict) else {}
    elif weekly:
        out(f"::warning::weekly.json 의 week({weekly.get('week')})가 지난주({start})와 달라 기본 선별로")
    if not picks:
        picks, summary = default_picks(cands, wc, order), {}
    picks = sorted(picks, key=lambda e: _topic_idx(order, e["topic"]))
    clean = {}
    for tid, line in summary.items():
        tp = [e for e in picks if e["topic"] == tid]
        line = re.sub(r"\s+", " ", str(line or "")).strip()[:160]
        if not tp or not line:
            continue
        bad = [n for n in numbers(line) if not supported(n, pick_pool(tp))]
        if bad:
            out(f"[검증] 주간 한 줄({tid})에 근거 없는 수치 {bad} → 지움")
            continue
        clean[tid] = line
    return picks, clean, by


def build_weekly(picks: list, summary: dict, cands: list, start: str, end: str, topics: list, by: str = "",
                 limit: int = 3800) -> list[str]:
    """주간 요약 메시지(텔레그램 HTML) 목록. 항목 줄은 일일 메시지와 같은 모양(item_block)이고 번호는 이어서 매긴다.
    길면 항목 경계에서 나눠 여러 통으로 보내고 머리줄에 (1/2) 를 단다."""
    tmeta = {t["id"]: t for t in topics}
    order = [t["id"] for t in topics]
    cnt = Counter(e["topic"] for e in cands)
    per = " · ".join(f"{tmeta.get(t, {}).get('short') or t} {cnt[t]}" for t in order + sorted(set(cnt) - set(order))
                     if cnt.get(t))
    intro = [f"지난주 발송 {len(cands)}건({per}) 중 핵심 {len(picks)}건"]
    if by == "auto":
        intro.append("주간 선별 단계가 비어 중요도 순으로 골랐어요")
    blocks, n = [], 0
    for tid in order + sorted({e["topic"] for e in picks} - set(order)):
        tp = [e for e in picks if e["topic"] == tid]
        if not tp:
            continue
        head = [f"<b>■ {esc(tmeta.get(tid, {}).get('title') or tid)}</b>"]
        if summary.get(tid):
            head.append(f"이번 주 — {esc(summary[tid])}")
        items = []
        for e in tp:
            n += 1
            items.append(item_block(n, item_from_dict(e["item"]), e["s"]))
        blocks.append((head, items))

    def size(lines):
        return len(re.sub(r"<[^>]+>", "", "\n".join(lines)))

    budget = limit - 12                                    # 머리줄 (i/n) 몫
    msgs, cur, has_item = [], [""] + [esc(x) for x in intro], False
    for head, items in blocks:
        for j, lines in enumerate(items):
            lead = [""] + head if j == 0 else []
            if has_item and size(cur + lead + [""] + lines) > budget:
                msgs.append(cur)
                cur, has_item = [""], False
                if j > 0:
                    lead = ["", head[0] + " (이어서)"]
            cur += lead + [""] + lines
            has_item = True
    msgs.append(cur)
    title = f"<b>기술 레이더 주간 요약</b> · {week_label(start, end)}"
    for i, m in enumerate(msgs, 1):
        m[0] = title + (f" ({i}/{len(msgs)})" if len(msgs) > 1 else "")
    return ["\n".join(m) for m in msgs]
