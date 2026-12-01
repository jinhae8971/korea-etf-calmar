#!/usr/bin/env python3
"""Tech Radar — OCR·L2(시맨틱) 라우팅 신기술 아침 알림 (2026-12-01 영길님 요청).

원천을 하루 한 번 확인해 새 항목만 @work_assi_my_bot(시크릿 WORK_BOT_TOKEN)으로 보낸다.
  · arXiv        — 기술보고서가 모델 공개보다 먼저 나오는 경우가 많다(Granite Docling V2: 논문 11/27 → 모델 11/30)
  · Hugging Face — 지켜보는 조직의 새 모델 + 키워드 인기순 검색(커뮤니티 양자화·재배포본 제외)
  · GitHub       — 핵심 저장소 릴리스, transformers·vLLM 의 모델 지원 PR, OmniDocBench 리더보드(README) 갱신
규칙: 발송 창 KST 07:00~12:00 의 첫 실행만 처리(하루 1회), 새 항목이 없으면 보내지 않음,
      매월 첫 월요일에 보낸 것이 없으면 생존 신고 1회, 수집이 이틀 연속 전부 실패하면 그때만 경보.
아침 실행은 Brief Conductor 가 07:41 에 workflow_dispatch 로 깨운다(이 계정 cron 은 몇 시간씩 밀림 — cron 은 예비).

모드: normal(기본, 상태 파일이 없으면 bootstrap) · dry_run(발송·저장 없이 미리보기) ·
      bootstrap(첫 알림 — 최근 며칠 치를 보내고 지금 보이는 항목을 전부 '본 것'으로 기록) · force(창·하루 1회 무시)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "settings.json")
STATE = os.path.join(HERE, "data", "state.json")
LATEST = os.path.join(HERE, "data", "latest.json")
MODES = ("normal", "dry_run", "bootstrap", "force")
UA = "tech-radar/1.0 (+https://github.com/jinhae8971/korea-etf-calmar)"
ATOM = "{http://www.w3.org/2005/Atom}"
ARX = "{http://arxiv.org/schemas/atom}"
HF_API = "https://huggingface.co/api/models"
GH_API = "https://api.github.com"
HF_EXPAND = ("createdAt", "lastModified", "likes", "tags", "pipeline_tag", "downloads")
WD = "월화수목금토일"
KINDS = (("model", "모델"), ("paper", "논문"), ("release", "릴리스"), ("pr", "모델 지원 PR"), ("readme", "리더보드"))
PERMISSIVE = ("apache-2.0", "mit", "bsd-2-clause", "bsd-3-clause", "cc-by-4.0", "cc0-1.0", "openmdw")
MSG_LIMIT = 3800


@dataclass
class Item:
    id: str
    topic: str
    kind: str                 # model | paper | release | pr | readme
    title: str
    url: str
    when: datetime            # 새로움 판단 시각(aware)
    score: float = 0.0
    facts: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)


class SendError(Exception):
    pass


# ---------------- HTTP ----------------
class Http:
    def __init__(self, gh_token: str | None = None, sleep=time.sleep):
        self.gh_token, self.sleep, self.calls = gh_token, sleep, 0

    def _open(self, req: urllib.request.Request, timeout: int = 25) -> bytes:
        self.calls += 1
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def get(self, url: str, headers: dict | None = None, tries: int = 3) -> bytes:
        h = {"User-Agent": UA, **(headers or {})}
        if url.startswith(GH_API):
            h.setdefault("Accept", "application/vnd.github+json")
            h["X-GitHub-Api-Version"] = "2022-11-28"
            if self.gh_token:
                h["Authorization"] = f"Bearer {self.gh_token}"
        last = ""
        for i in range(tries):
            try:
                return self._open(urllib.request.Request(url, headers=h))
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code}"
                if e.code in (400, 401, 404, 410, 422):
                    break
                wait = 3 * (i + 1) ** 2
                ra = e.headers.get("Retry-After") if e.headers else None
                if ra and ra.isdigit():
                    wait = min(int(ra), 30)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                last = type(e).__name__
                wait = 3 * (i + 1) ** 2
            if i < tries - 1:
                self.sleep(wait)
        raise RuntimeError(last or "요청 실패")

    def get_json(self, url: str, headers: dict | None = None):
        return json.loads(self.get(url, headers).decode("utf-8"))

    def post_form(self, url: str, data: dict, timeout: int = 20) -> tuple[int, dict]:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"User-Agent": UA})
        self.calls += 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read().decode() or "{}")
            except (ValueError, OSError):
                return e.code, {}
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return 0, {"description": type(e).__name__}


# ---------------- 공통 ----------------
def load_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def parse_ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def in_window(now: datetime, win: list) -> bool:
    hm = now.strftime("%H:%M")
    return win[0] <= hm < win[1]


def term_hit(term: str, text: str) -> bool:
    """대문자가 섞인 용어(약어·고유명)는 대소문자 그대로 — 'democracy' 의 ocr 같은 오탐을 막는다."""
    if any(c.isupper() for c in term):
        return term in text
    return re.search(r"(?<![a-z])" + re.escape(term), text.lower()) is not None


# ---------------- arXiv ----------------
def score_paper(title: str, abstract: str, rules: dict) -> tuple[float, list]:
    text = f"{title} {abstract}"
    strong = [t for t in rules.get("strong", []) if term_hit(t, text)]
    weak = [t for t in rules.get("weak", []) if term_hit(t, text)]
    s = 2 * len(strong) + len(weak)
    if any(term_hit(t, title) for t in rules.get("strong", []) + rules.get("weak", [])):
        s += 2
    s -= 4 * sum(1 for t in rules.get("negative", []) if term_hit(t, text))
    return s, strong


def parse_arxiv(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    out = []
    for e in root.findall(ATOM + "entry"):
        m = re.search(r"/abs/(.+?)(v\d+)?$", (e.findtext(ATOM + "id") or "").strip())
        if not m:
            continue
        pc = e.find(ARX + "primary_category")
        out.append({
            "aid": m.group(1),
            "title": clip(e.findtext(ATOM + "title") or "", 300),
            "abstract": re.sub(r"\s+", " ", e.findtext(ATOM + "summary") or "").strip(),
            "published": parse_ts(e.findtext(ATOM + "published")),
            "cat": pc.get("term") if pc is not None else "",
        })
    return out


def arxiv_items(topic: dict, entries: list[dict]) -> list[Item]:
    rules, items = topic["arxiv"], []
    for p in entries:
        if not p["published"]:
            continue
        s, strong = score_paper(p["title"], p["abstract"], rules)
        if s < rules.get("min_score", 5) or len(strong) < rules.get("min_strong", 0):
            continue
        facts = [p["published"].astimezone(KST).strftime("%m/%d"), p["cat"]] + strong[:2]
        if rules.get("semantic_terms") and any(term_hit(t, p["title"] + " " + p["abstract"]) for t in rules["semantic_terms"]):
            facts.append("시맨틱")
        items.append(Item(f"arxiv:{p['aid']}", topic["id"], "paper", clip(p["title"], 110),
                          f"https://arxiv.org/abs/{p['aid']}", p["published"], s, [f for f in facts if f]))
    return items


# ---------------- Hugging Face ----------------
def hf_url(**params) -> str:
    return HF_API + "?" + urllib.parse.urlencode(params) + "".join(f"&expand[]={e}" for e in HF_EXPAND)


def family(name: str, deriv_re: str) -> str:
    pat = re.compile(r"[-_.]" + deriv_re + r"$", re.I)
    prev = None
    while prev != name:
        prev, name = name, pat.sub("", name)
    return name


def model_facts(row: dict) -> list[str]:
    tags = row.get("tags") or []
    lic = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), "")
    facts = []
    if lic:
        if any(lic.startswith(p) for p in PERMISSIVE):
            facts.append(f"{lic}(상업 가능)")
        elif "-nc" in lic or "noncommercial" in lic:
            facts.append(f"{lic}(비상업)")
        elif lic == "other":
            facts.append("라이선스 별도 확인")
        else:
            facts.append(lic)
    if "ko" in tags:
        facts.append("한국어")
    if "vllm" in tags:
        facts.append("vLLM")
    facts.append(f"좋아요 {row.get('likes', 0)}")
    return facts


def hf_items(topic: dict, by_author: dict, by_search: dict, now: datetime, cfg: dict, window_days: int = 30) -> list[Item]:
    """지켜보는 조직: 이름 필터 + '새로 만듦'(생성일이 창 안) 또는 '막 공개됨'(수정일이 창 안이고 30일 내려받기가 적음 —
    비공개로 먼저 만들어 두고 나중에 공개하는 경우, 예: Granite Docling V2 500M 은 7월 생성·11/30 공개).
    그 밖의 조직: 인기(좋아요)·최근 생성·파생본 제외를 함께 본다. 같은 계열(-mlx 등)은 한 줄로 묶는다."""
    h = topic["hf"]
    deriv = re.compile(cfg["derivative_re"], re.I)
    created_max = now - timedelta(days=cfg["model_created_within_days"])
    win = now - timedelta(days=window_days)
    fams: dict[tuple, list] = {}
    watched = {a.lower() for a in h.get("authors", [])}
    for author, rows in by_author.items():
        for r in rows:
            name = r["id"].split("/", 1)[-1]
            if not re.search(h["author_name_re"], name, re.I) or (r.get("likes") or 0) < cfg.get("min_likes_watched", 0):
                continue
            c, m = parse_ts(r.get("createdAt")), parse_ts(r.get("lastModified"))
            if not c or c < created_max:
                continue
            if c >= win:
                when = c
            elif m and m >= win and (r.get("downloads") or 0) < cfg.get("new_public_max_downloads", 2000):
                when = m
            else:
                continue
            fams.setdefault((author.lower(), family(name, cfg["derivative_re"]).lower()), []).append((r, when))
    for term, rows in by_search.items():
        for r in rows:
            author, name = (r["id"].split("/", 1) + [""])[:2]
            if author.lower() in watched or deriv.search(name):
                continue
            if not re.search(h["search_name_re"], name, re.I):
                continue
            if h.get("exclude_re") and re.search(h["exclude_re"], r["id"], re.I):
                continue
            if h.get("pipelines") is not None and r.get("pipeline_tag") not in h["pipelines"]:
                continue
            if (r.get("likes") or 0) < h.get("min_likes_other", 10):
                continue
            c = parse_ts(r.get("createdAt"))
            if not c:
                continue
            fams.setdefault((author.lower(), name.lower()), []).append((r, c))
    items = []
    for (_, fam), rows in fams.items():
        uniq = {r["id"]: (r, t) for r, t in rows}
        rows = list(uniq.values())
        if all(deriv.search(x[0]["id"].split("/", 1)[-1]) for x in rows):
            continue                      # 양자화·포맷 변형만 새로 올라온 계열(본 모델은 이미 공개됨)은 알리지 않는다
        base = [x for x in rows if x[0]["id"].split("/", 1)[-1].lower() == fam] or \
            sorted(rows, key=lambda x: -(x[0].get("likes") or 0))
        r, t = base[0]
        facts = model_facts(r)
        if len(rows) > 1:
            facts.append(f"+변형 {len(rows) - 1}")
        arx = next((x.split(":", 1)[1] for x in (r.get("tags") or []) if x.startswith("arxiv:")), None)
        if arx:
            facts.append(f"논문 {arx}")
        when = max(tt for _, tt in rows)
        it = Item(f"hf:{r['id']}", topic["id"], "model", r["id"], f"https://huggingface.co/{r['id']}", when,
                  float(r.get("likes") or 0), facts, {"variants": [x[0]["id"] for x in rows]})
        items.append(it)
    return items


def fmt_params(total, min_show: int = 50_000_000) -> str | None:
    if not total or total < min_show:
        return None
    return f"{total / 1e9:.2f}B" if total >= 1e9 else f"{total / 1e6:.0f}M"


# ---------------- GitHub ----------------
def release_items(topic: dict, repo: str, rows: list) -> list[Item]:
    out = []
    for r in rows or []:
        if r.get("draft"):
            continue
        t = parse_ts(r.get("published_at") or r.get("created_at"))
        if not t:
            continue
        tag = r.get("tag_name") or ""
        m = re.search(r"github\.com/([^/]+/[^/]+)/releases", r.get("html_url") or "")
        shown = m.group(1) if m else repo                 # 이름이 바뀐 저장소는 실제 이름으로(예: archgw → plano)
        facts = [t.astimezone(KST).strftime("%m/%d")] + (["프리릴리스"] if r.get("prerelease") else [])
        out.append(Item(f"gh-rel:{repo}@{tag}", topic["id"], "release", f"{shown} {tag}",
                        r.get("html_url") or f"https://github.com/{repo}/releases", t, 0, facts, {"repo": shown}))
    return out


def pr_items(topic: dict, rows: list) -> list[Item]:
    g = topic.get("github") or {}
    terms = [x.lower() for x in g.get("pr_terms", [])]
    excl = re.compile(g["pr_exclude_re"], re.I) if g.get("pr_exclude_re") else None
    out = []
    for r in rows or []:
        t = parse_ts(r.get("created_at"))
        m = re.search(r"repos/([^/]+/[^/]+)$", r.get("repository_url") or "")
        title = r.get("title") or ""
        if not t or not m or (terms and not any(x in title.lower() for x in terms)) or (excl and excl.search(title)):
            continue
        repo = m.group(1)
        merged = bool((r.get("pull_request") or {}).get("merged_at"))
        state = "병합" if merged else ("열림" if r.get("state") == "open" else "닫힘")
        out.append(Item(f"gh-pr:{repo}#{r.get('number')}", topic["id"], "pr",
                        clip(f"{repo.split('/')[1]} #{r.get('number')} {r.get('title', '')}", 110),
                        r.get("html_url") or "", t, 0, [t.astimezone(KST).strftime("%m/%d"), state]))
    return out


def readme_items(topic: dict, repo: str, rows: list) -> list[Item]:
    out = []
    for c in rows or []:
        t = parse_ts(((c.get("commit") or {}).get("committer") or {}).get("date"))
        msg = ((c.get("commit") or {}).get("message") or "").splitlines()[0] if c.get("commit") else ""
        if not t:
            continue
        out.append(Item(f"gh-readme:{repo}@{(c.get('sha') or '')[:12]}", topic["id"], "readme",
                        clip(f"{repo.split('/')[1]} README 갱신 — {msg}", 110), c.get("html_url") or "", t, 0,
                        [t.astimezone(KST).strftime("%m/%d"), "리더보드 변경 가능성"]))
    return out


# ---------------- 수집 ----------------
def collect(cfg: dict, http: Http, now: datetime, windows: dict, out=print) -> tuple[list, dict]:
    """모든 원천을 돈다. 원천 하나가 실패해도 나머지는 계속한다. status[원천] = {ok, fail, errors}."""
    status = {k: {"ok": 0, "fail": 0, "errors": []} for k in ("arxiv", "hf", "github")}
    items: list[Item] = []

    def guard(kind: str, label: str, fn):
        try:
            res = fn()
            status[kind]["ok"] += 1
            return res
        except Exception as e:  # noqa: BLE001 — 원천 하나의 실패가 전체를 막지 않게
            status[kind]["fail"] += 1
            status[kind]["errors"].append(f"{label}: {str(e)[:80]}")
            out(f"[수집 실패] {label}: {e}")
            return None

    for i, topic in enumerate(cfg["topics"]):
        a = topic.get("arxiv")
        if a:
            if i:
                http.sleep(3)          # arXiv API 예절: 요청 간 3초
            url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
                {"search_query": a["query"], "sortBy": "submittedDate", "sortOrder": "descending",
                 "max_results": a.get("max_results", 100)})
            entries = guard("arxiv", f"arXiv {topic['id']}", lambda u=url: parse_arxiv(http.get(u)))
            if entries is not None:
                items += arxiv_items(topic, entries)
        h = topic.get("hf")
        if h:
            by_author, by_search = {}, {}
            for au in h.get("authors", []):
                rows = guard("hf", f"HF {au}", lambda au=au: http.get_json(
                    hf_url(author=au, sort="lastModified", direction=-1, limit=25)))
                if rows is not None:
                    by_author[au] = rows
            for term in h.get("search", []):
                rows = guard("hf", f"HF 검색 {term}", lambda term=term: http.get_json(
                    hf_url(search=term, sort="trendingScore", direction=-1, limit=50)))
                if rows is not None:
                    by_search[term] = rows
            items += hf_items(topic, by_author, by_search, now, cfg, windows["model"])
        g = topic.get("github") or {}
        for repo in g.get("releases", []):
            rows = guard("github", f"릴리스 {repo}", lambda repo=repo: http.get_json(f"{GH_API}/repos/{repo}/releases?per_page=5"))
            if rows is not None:
                items += release_items(topic, repo, rows)
        if g.get("pr_repos") and g.get("pr_terms"):
            since = (now - timedelta(days=windows["pr"])).strftime("%Y-%m-%d")
            repos = " ".join(f"repo:{r}" for r in g["pr_repos"])
            for term in g["pr_terms"]:
                q = f'{repos} is:pr in:title "{term}" created:>={since}'
                url = f"{GH_API}/search/issues?" + urllib.parse.urlencode({"q": q, "sort": "created", "order": "desc", "per_page": 10})
                res = guard("github", f"PR 검색 {term}", lambda url=url: http.get_json(url))
                if res is not None:
                    items += pr_items(topic, res.get("items", []))
        for repo in g.get("readme", []):
            since = (now - timedelta(days=windows["readme"])).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            rows = guard("github", f"README {repo}", lambda repo=repo, since=since: http.get_json(
                f"{GH_API}/repos/{repo}/commits?" + urllib.parse.urlencode({"path": "README.md", "since": since, "per_page": 5})))
            if rows is not None:
                items += readme_items(topic, repo, rows)
    # 같은 항목이 두 주제에 걸리면 앞 주제(OCR)에만 둔다
    seen, uniq = set(), []
    for it in items:
        if it.id in seen:
            continue
        seen.add(it.id)
        uniq.append(it)
    return uniq, status


def select_new(items: list, seen: dict, now: datetime, windows: dict) -> list:
    return [it for it in items if it.id not in seen and it.when >= now - timedelta(days=windows[it.kind])]


def enrich_sizes(items: list, http: Http, cap: int, min_show: int = 50_000_000) -> None:
    """보낼 모델만 파라미터 수를 붙인다(실패하면 생략)."""
    for it in sorted([i for i in items if i.kind == "model"], key=lambda i: -i.score)[:cap]:
        try:
            d = http.get_json(f"{HF_API}/{it.title}?expand[]=safetensors")
            p = fmt_params((d.get("safetensors") or {}).get("total"), min_show)
            if p:
                it.facts.insert(min(1, len(it.facts)), p)
        except Exception:  # noqa: BLE001
            pass


# ---------------- 메시지 ----------------
def sort_kind(kind: str, group: list) -> list:
    if kind in ("model", "paper"):
        return sorted(group, key=lambda i: (-i.score, -i.when.timestamp()))
    return sorted(group, key=lambda i: -i.when.timestamp())


def build_message(topic: dict, items: list, now: datetime, caps: dict, first: bool = False, note: str = "") -> str:
    caps = dict(caps)
    while True:
        lines = [f"<b>{esc(topic['title'])} 신기술</b> · {now:%m/%d}({WD[now.weekday()]})"]
        if first:
            lines.append("첫 알림이에요 — 최근 며칠 치 소식으로 연결을 확인해요.")
        lines.append(f"새 소식 {len(items)}건")
        for kind, label in KINDS:
            group = sort_kind(kind, [i for i in items if i.kind == kind])
            if not group:
                continue
            if kind == "release":                      # 같은 저장소의 잇단 릴리스는 최신 하나로(Docling 은 거의 매일 냄)
                heads: dict = {}
                for it in group:
                    heads.setdefault(it.extra.get("repo", it.title.split(" ")[0]), []).append(it)
                group = [replace(v[0], facts=v[0].facts + [f"+이전 {len(v) - 1}개"]) if len(v) > 1 else v[0]
                         for v in heads.values()]
            cap = max(1, caps.get(kind, 5))
            lines += ["", f"<b>{label}</b>"]
            for it in group[:cap]:
                lines.append(f'• <a href="{esc(it.url)}">{esc(it.title)}</a>')
                if it.facts:
                    lines.append("   " + esc(" · ".join(str(f) for f in it.facts)))
            if len(group) > cap:
                lines.append(f"   외 {len(group) - cap}건")
        if note:
            lines += ["", esc(note)]
        text = "\n".join(lines)
        visible = len(re.sub(r"<[^>]+>", "", text))
        if visible <= MSG_LIMIT or all(v <= 1 for v in caps.values()):
            return text
        caps = {k: max(1, v - 1) for k, v in caps.items()}


def failure_note(status: dict) -> str:
    bad = [k for k, v in status.items() if v["fail"]]
    if not bad:
        return ""
    names = {"arxiv": "arXiv", "hf": "Hugging Face", "github": "GitHub"}
    return "일부 수집 실패: " + ", ".join(f"{names[k]} {status[k]['fail']}건" for k in bad)


def first_monday(now: datetime) -> bool:
    return now.weekday() == 0 and now.day <= 7


# ---------------- 텔레그램 ----------------
def send_telegram(http: Http, token: str, chat_id: str, text: str) -> int:
    code, payload = http.post_form(f"https://api.telegram.org/bot{token}/sendMessage",
                                   {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": "true"})
    if code == 200 and payload.get("ok"):
        return int(payload["result"]["message_id"])
    desc = str(payload.get("description", ""))[:200].replace(token, "***")
    hint = " — 텔레그램에서 봇 대화창의 '시작'을 눌러야 보낼 수 있어요" if code == 403 else ""
    raise SendError(f"HTTP {code} {desc}{hint}")


# ---------------- 실행 ----------------
def run(mode: str, http: Http, env: dict, now: datetime, cfg: dict | None = None,
        state_path: str = STATE, latest_path: str = LATEST, out=print) -> int:
    if mode not in MODES:
        out(f"알 수 없는 모드: {mode}")
        return 2
    cfg = cfg or load_json(SETTINGS)
    prev = load_json(state_path, None)
    if mode == "normal" and prev is None:
        mode = "bootstrap"
        out("상태 파일이 없어 첫 알림(bootstrap)으로 실행")
    st = prev or {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0}
    today = now.strftime("%Y-%m-%d")
    if mode == "normal":
        if st.get("processed_date") == today:
            out(f"오늘({today}) 이미 처리함 — 종료")
            return 0
        if not in_window(now, cfg["send_window_kst"]):
            out(f"발송 창 {cfg['send_window_kst'][0]}~{cfg['send_window_kst'][1]} 밖({now:%H:%M}) — 다음 아침으로 넘김")
            return 0
    windows = cfg["bootstrap_days"] if mode == "bootstrap" else cfg["lookback_days"]
    items, status = collect(cfg, http, now, windows, out=out)
    out("수집 " + " · ".join(f"{k} 성공 {v['ok']}/실패 {v['fail']}" for k, v in status.items()) + f" · 후보 {len(items)}건")

    token = env.get("WORK_BOT_TOKEN") or ""
    chat = env.get("WORK_CHAT_ID") or env.get("TELEGRAM_CHAT_ID") or ""

    # 전 원천 실패: 1회는 기록만, 2회 연속부터 경보 1번 + 실패 종료(멱등하게 다음 실행에서 다시 시도)
    if not any(v["ok"] for v in status.values()):
        if mode == "dry_run":
            return 1
        st["consecutive_fail"] = int(st.get("consecutive_fail", 0)) + 1
        out(f"::warning::모든 원천 수집 실패 ({st['consecutive_fail']}회 연속)")
        if st["consecutive_fail"] >= 2 and token and chat and not st.get("fail_alerted"):
            try:
                send_telegram(http, token, chat, f"<b>기술 레이더</b> · 수집 실패 {st['consecutive_fail']}회 연속\n"
                              + esc(failure_note(status)))
                st["fail_alerted"] = True
            except SendError as e:
                out(f"경보 발송 실패: {e}")
        save_json(state_path, st)
        return 1 if st["consecutive_fail"] >= 2 else 0

    new = select_new(items, st["seen"], now, windows)
    caps = cfg["caps"]
    note = failure_note(status)
    msgs = []                                    # (topic_id, [items], text)
    for topic in cfg["topics"]:
        its = [i for i in new if i.topic == topic["id"]]
        if not its:
            continue
        enrich_sizes(its, http, caps.get("model", 6), cfg.get("min_param_show", 50_000_000))
        msgs.append((topic["id"], its, build_message(topic, its, now, caps, first=(mode == "bootstrap"))))
    if note and msgs:
        tid, its, _ = msgs[-1]
        topic = next(t for t in cfg["topics"] if t["id"] == tid)
        msgs[-1] = (tid, its, build_message(topic, its, now, caps, first=(mode == "bootstrap"), note=note))
    if mode == "bootstrap" and not msgs:
        msgs.append(("info", [], f"<b>기술 레이더</b> · {now:%m/%d}({WD[now.weekday()]})\n"
                                 "첫 알림이에요 — 연결 확인. 최근 며칠 사이 새 소식은 없어요."))
    month = now.strftime("%Y-%m")
    heartbeat = False
    if not msgs and mode in ("normal", "force") and first_monday(now) and st.get("heartbeat_month") != month:
        recent = [x for x in st.get("sent_log", []) if x.get("date", "") >= (now - timedelta(days=30)).strftime("%Y-%m-%d")]
        cnt = {t["id"]: sum(x.get("count", 0) for x in recent if x.get("topic") == t["id"]) for t in cfg["topics"]}
        msgs.append(("heartbeat", [], f"<b>기술 레이더</b> · {now:%m/%d}({WD[now.weekday()]})\n정상 동작 중이에요. "
                                      f"지난 30일 알림 OCR {cnt.get('ocr', 0)}건 · L2 {cnt.get('l2', 0)}건"))
        heartbeat = True

    latest = {"as_of_kst": now.strftime("%Y-%m-%d %H:%M"), "mode": mode, "status": status,
              "candidates": len(items), "new": {t["id"]: sum(1 for i in new if i.topic == t["id"]) for t in cfg["topics"]},
              "messages": [m[2] for m in msgs]}
    for _, _, text in msgs:
        out("----- 메시지 -----\n" + text)
    if mode == "dry_run":
        out(f"DRY RUN — 발송·저장 없음 (새 항목 {len(new)}건, 메시지 {len(msgs)}개)")
        return 0
    if msgs and not (token and chat):
        out("::warning::WORK_BOT_TOKEN 또는 TELEGRAM_CHAT_ID 시크릿이 없어 발송을 건너뜀 — 항목은 다음 실행으로 넘김")
        return 0

    code = 0
    sent_ids: list[str] = []
    sent_log = st.get("sent_log", [])
    for tid, its, text in msgs:
        try:
            mid = send_telegram(http, token, chat, text)
            out(f"[telegram] 발송 완료 ({tid}, message_id {mid})")
            sent_ids += [i.id for i in its]
            if tid in {t["id"] for t in cfg["topics"]}:
                sent_log.append({"date": today, "topic": tid, "count": len(its)})
        except SendError as e:
            out(f"::error::[telegram] 발송 실패 ({tid}): {e}")
            code = 1
            break
    keep_after = (now - timedelta(days=cfg["seen_keep_days"])).strftime("%Y-%m-%d")
    seen = {k: v for k, v in st["seen"].items() if v >= keep_after}
    record = [i.id for i in items] if (mode == "bootstrap" and code == 0) else sent_ids
    if code == 0:
        record += [i.id for i in new]            # 새로 본 것은 표시 상한 밖이어도 다시 알리지 않는다
    for i in record:
        seen.setdefault(i, today)
    st.update({"seen": seen, "consecutive_fail": 0, "fail_alerted": False,
               "sent_log": [x for x in sent_log if x.get("date", "") >= (now - timedelta(days=60)).strftime("%Y-%m-%d")]})
    if code == 0:
        st["processed_date"] = today
        if heartbeat:
            st["heartbeat_month"] = month
    save_json(state_path, st)
    save_json(latest_path, latest)
    return code


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="OCR·L2 라우팅 신기술 레이더")
    ap.add_argument("--mode", default=os.environ.get("MODE") or "normal")
    ap.add_argument("--now", help="점검용 KST 시각, 예: 2026-12-02T07:45")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now).replace(tzinfo=KST) if a.now else datetime.now(KST)
    http = Http(gh_token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))
    try:
        return run(a.mode.strip(), http, os.environ, now)
    finally:
        print(f"HTTP 호출 {http.calls}회")


if __name__ == "__main__":
    sys.exit(main())
