"""tech_radar 선별·정제 단계 (2026-12-02 영길님 지적 반영).

"새로운 게 올라왔다고만 주면 안 돼 — 기존 SOTA 대비 성능 차이·핵심 기능 차이를 요약해서 같이 보여줘야지."

흐름
  1. 원문 모으기 — 모델 카드의 소개·벤치·라이선스 부분, 연결된 논문 초록, 논문 초록, 릴리스 노트, PR 본문,
     리더보드 README 변경분.
  2. 기준표 — 주제별 공식 리더보드를 매번 새로 읽는다(값을 코드에 적어 두지 않는다).
     OCR: OmniDocBench README 의 end-to-end 표, L2: RouterArena README 의 리더보드.
  3. 요약 — GitHub Models(워크플로 기본 토큰 + permissions: models: read, 새 시크릿 없음)로 항목마다
     무엇·SOTA 대비·핵심 차이·우리 과제 와 중요도(1~5)를 JSON 으로 받는다.
  4. 검증 — 근거(원문·기준표)에 없는 숫자가 들어간 문장은 지운다. 반올림만 허용.
  5. 선별 — 중요도가 기준(기본 3) 이상인 것만 보내고, 나머지는 사유와 함께 한 줄로 '제외'에 적는다.
"""
from __future__ import annotations

import base64
import html
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

MODELS_URL = "https://models.github.ai/inference/chat/completions"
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
               "github", "readme", "llm", "llms", "vision", "language", "technical", "report", "with", "from", "for"}


class LLMError(Exception):
    def __init__(self, msg: str, fatal: bool = False):
        super().__init__(msg)
        self.fatal = fatal


class TooLong(LLMError):
    pass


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


PARSERS = {"omnidocbench": parse_omnidocbench, "routerarena": parse_routerarena}


def load_reference(topic: dict, http, out=print) -> dict | None:
    ref = topic.get("reference")
    if not ref:
        return None
    try:
        md = http.get(ref["url"]).decode("utf-8", "replace")
        res = PARSERS[ref["kind"]](md)
        if res:
            res["top"] = ref.get("top", 10)
        else:
            out(f"[기준표] {ref['kind']} 표를 찾지 못함")
        return res
    except Exception as e:  # noqa: BLE001
        out(f"[기준표] {ref.get('kind')} 읽기 실패: {e}")
        return None


def ref_line(r: dict, kind: str) -> str:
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
    val = r["overall"] if ref["title"] == "OmniDocBench" else r["arena"]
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


# ---------------- GitHub Models ----------------
class GHModels:
    """GitHub Models(OpenAI 호환 chat/completions). Actions 기본 토큰에 permissions: models: read 가 있으면 된다.
    무료 한도(분당 10~15회, 요청당 입력 8천 토큰)를 넘지 않게 호출 사이를 띄우고, 한도에 걸리면 다음 모델로 넘어간다."""

    def __init__(self, http, token: str, models: list, gap_sec: float = 7.0, out=print):
        self.http, self.token, self.models, self.gap, self.out = http, token, list(models), gap_sec, out
        self.calls, self.used, self.dead = 0, None, set()

    def chat_json(self, system: str, user: str, max_tokens: int = 900) -> dict:
        last = "사용할 모델 없음"
        for m in self.models:
            if m in self.dead:
                continue
            use_format = True
            for attempt in range(3):
                if self.calls:
                    self.http.sleep(self.gap)
                self.calls += 1
                body = {"model": m, "temperature": 0.1, "max_tokens": max_tokens,
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
                if use_format:
                    body["response_format"] = {"type": "json_object"}
                code, payload, hdr = self.http.post_json(
                    MODELS_URL, body, {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                                       "X-GitHub-Api-Version": "2022-11-28"})
                if code == 200:
                    try:
                        obj = parse_json_obj(payload["choices"][0]["message"]["content"])
                        self.used = m
                        return obj
                    except (KeyError, IndexError, TypeError, ValueError) as e:
                        detail = payload.get("message") if isinstance(payload, dict) else None
                        last = f"{m}: 응답 해석 실패({detail or type(e).__name__ + ' ' + str(e)[:60]})"
                        self.out(f"[요약] {last}")
                        continue
                err = payload.get("error") if isinstance(payload, dict) else None
                msg = (err.get("message") if isinstance(err, dict) else None) or (payload or {}).get("message") or ""
                code_s = (err.get("code") if isinstance(err, dict) else "") or ""
                msg = str(msg)[:200]
                if self.token and len(self.token) >= 8:
                    msg = msg.replace(self.token, "***")
                if code == 413 or "tokens_limit" in str(code_s) or "too large" in msg.lower():
                    raise TooLong(f"{m}: 입력이 큼({msg[:80]})")
                if code in (401, 403):
                    raise LLMError(f"GitHub Models 권한 없음(HTTP {code}) — 워크플로 permissions 에 models: read 필요. {msg[:80]}",
                                   fatal=True)
                if code == 400 and use_format and "response_format" in msg:
                    use_format = False
                    continue
                if code == 429:
                    ra = (hdr or {}).get("Retry-After") or (hdr or {}).get("retry-after") or ""
                    wait = int(ra) if str(ra).isdigit() else 20
                    if attempt == 0 and wait <= 60:
                        self.out(f"[요약] {m} 호출 한도 — {wait}초 뒤 다시")
                        self.http.sleep(wait)
                        continue
                    self.dead.add(m)
                    last = f"{m}: 호출 한도(429) {msg[:80]}"
                    break
                if code in (400, 404) and ("model" in msg.lower() or "unknown" in msg.lower()):
                    self.dead.add(m)
                last = f"{m}: HTTP {code} {msg[:120]}"
                break
        raise LLMError(last)


def make_llm(http, env: dict, cfg: dict, out=print):
    token = env.get("MODELS_TOKEN") or env.get("GH_TOKEN") or env.get("GITHUB_TOKEN") or ""
    if not token:
        return None
    b = cfg.get("brief", {})
    return GHModels(http, token, b.get("models", ["openai/gpt-4.1", "openai/gpt-4.1-mini"]), b.get("call_gap_sec", 7), out)


# ---------------- 요약 ----------------
SYSTEM = """너는 매일 아침 {topic} 신기술 소식을 골라 정리하는 기술 레이더 편집자다. 독자는 이 분야를 잘 아는 그룹장이고 휴대폰으로 항목당 10초 안에 읽는다.
규칙
1. 숫자는 [근거]와 [기준표]에 적힌 것만 그대로 옮긴다. 근거에 없는 숫자를 만들거나 차이·비율을 계산하지 않는다. 비교는 "A 85.24 vs B 78.50"처럼 두 값을 나란히 쓴다.
2. 원문(모델 카드·논문·릴리스 노트)이 스스로 밝힌 수치 뒤에는 "(자체 발표)", [기준표]에서 가져온 수치 뒤에는 "(공식 리더보드)"를 붙인다.
3. perf: 같은 벤치가 [기준표]에 있으면 기준표 1위·상위권과 비교한다. 다른 벤치뿐이면 원문이 비교한 가장 강한 상대와의 수치를 쓴다. 벤치 수치가 없으면 "{no_bench}"이라고만 쓴다.
4. 릴리스·PR이면 perf에 이전 버전 대비 정확도·속도 변화(수치가 있으면), diff에 새로 지원하는 모델·기능을 쓴다. 리더보드 갱신이면 perf에 새로 오른 모델과 순위·점수를 쓴다.
5. what: 무엇인지(누가 만든, 어떤 구조·크기, 입력→출력). diff: 기존 대표 모델·도구와 다른 핵심 기능 1~2개.
6. for_us: [우리 과제] 관점의 시사점 한 문장(라이선스·한국어·서빙 방식 같은 실제 제약 포함). 관련이 없으면 빈 문자열.
7. 각 필드는 한국어 한 문장, 90자 이내. 모델·벤치·기술 이름은 영어 그대로 쓰고 홍보성 표현은 뺀다.
8. importance: 5=SOTA 경신·근접(기준표 상위 3위권 또는 그에 준하는 자체 발표)이거나 우리 과제에 바로 쓸 수 있음 / 4=의미 있는 성능 향상·새 모델 지원·큰 속도 개선 / 3=참고할 만한 새 기능·방법 / 2=소규모 개선·버그 수정·문서·의존성 변경 / 1=주제와 무관·파생본·중복.
9. drop_reason: importance가 2 이하일 때 제외 사유를 15자 이내로(예: "버그 수정 위주", "웹 HTML 추출용").
[우리 과제] {focus}
JSON 객체 하나만 출력한다: {{"importance": 정수, "what": "", "perf": "", "diff": "", "for_us": "", "drop_reason": ""}}"""


def item_header(it) -> str:
    facts = " · ".join(str(f) for f in it.facts)
    extra = ""
    if it.kind == "model":
        base = [t.split(":", 1)[1] for t in it.extra.get("tags", []) if t.startswith("base_model:") and t.count(":") == 1]
        if base:
            extra = f" | base_model: {base[0]}"
        if it.extra.get("pipeline"):
            extra += f" | pipeline: {it.extra['pipeline']}"
    return f"[항목] 종류: {KIND_KO.get(it.kind, it.kind)} | 이름: {it.title} | 정보: {facts}{extra} | 링크: {it.url}"


def summarize(it, evidence: str, ref: dict | None, topic: dict, llm, cfg: dict, out=print) -> dict:
    b = cfg.get("brief", {})
    system = SYSTEM.format(topic=topic["title"], focus=topic.get("focus", ""), no_bench=NO_BENCH)
    refb = reference_block(ref, it.title)
    ev = evidence
    for _ in range(3):
        user = "\n".join(x for x in (item_header(it), "[근거]\n" + ev, refb) if x)
        try:
            raw = llm.chat_json(system, user, b.get("max_tokens", 900))
            break
        except TooLong:
            if len(ev) < 1500:
                raise
            ev = ev[: len(ev) // 2]
            out(f"[요약] 입력이 커서 근거를 {len(ev)}자로 줄여 다시: {it.title}")
    else:
        raise LLMError("입력 축소 후에도 실패")
    try:
        imp = int(raw.get("importance", 0))
    except (TypeError, ValueError):
        imp = 0
    s = {"importance": max(1, min(5, imp or 1))}
    for k in FIELDS + ("drop_reason",):
        v = raw.get(k, "")
        s[k] = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:160]
    pool = number_pool(evidence, refb, item_header(it))
    removed = verify(s, pool)
    for k, bad in removed:
        out(f"[검증] 근거에 없는 수치 {bad} → '{k}' 지움: {it.title}")
    s["removed"] = [k for k, _ in removed]
    return s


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


def curate_topic(topic: dict, items: list, http, llm, ref: dict | None, cfg: dict, out=print) -> Brief:
    b = cfg.get("brief", {})
    heads, covered = group_releases(items)
    cands = sorted(heads, key=lambda i: (KIND_ORDER.get(i.kind, 9), -i.score, -i.when.timestamp()))
    res = Brief(covered=covered)
    if llm is None:
        res.failed = cands
        res.errors.append("요약 엔진 없음(MODELS_TOKEN 없음)")
        return res
    budget = int(b.get("max_llm_calls_per_topic", 12))
    min_imp = int(b.get("min_importance", 3))
    for n, it in enumerate(cands):
        if budget <= 0:
            res.skipped.append(it)
            continue
        ev = gather_evidence(it, http, int(b.get("evidence_chars", 9000)))
        try:
            s = summarize(it, ev, ref, topic, llm, cfg, out)
        except LLMError as e:
            res.failed.append(it)
            res.errors.append(str(e)[:200])
            out(f"[요약 실패] {it.title}: {e}")
            if e.fatal:
                res.failed += cands[n + 1:]
                break
            continue
        finally:
            budget -= 1
        if s["importance"] >= min_imp:
            res.kept.append((it, s))
        else:
            res.dropped.append((it, s.get("drop_reason") or "중요도 낮음"))
    res.kept.sort(key=lambda x: (-x[1]["importance"], KIND_ORDER.get(x[0].kind, 9), -x[0].score))
    return res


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


def item_block(n: int, it, s: dict) -> list[str]:
    facts = [str(f) for f in it.facts if not str(f).startswith("논문 ")]
    mark = "[주목] " if s["importance"] >= 5 else ""
    head = f"<b>{n}. {esc(mark)}{esc(display_name(it))}</b>"
    if facts:
        head += " · " + esc(" · ".join(facts))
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
        hl = ref_headline(ref)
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
