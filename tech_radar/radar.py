#!/usr/bin/env python3
"""Tech Radar — OCR·L2(시맨틱) 라우팅 신기술 아침 알림 (2026-12-01 영길님 요청).
2026-12-08 영길님 요청("엔비디아 칩네모같은 특화모델도 추가") — 세 번째 주제 '도메인 특화 sLLM'(settings.json 의 domain).
2026-12-09 영길님 요청("특화 브이엘엠과 스웜에이전트오케스트레이션도 추가해줘") — '특화 VLM'(vlm)·'스웜 에이전트 오케스트레이션'(swarm).
2026-12-09 영길님 요청("연구개발 및 사무업무에 특화된 툴도 추가해줘") — '연구개발·사무 특화 툴'(tools, 기준표 BFCL).
2026-12-15 영길님 요청("임베딩모델도 포함" → "추가해줘") — '임베딩·리랭커'(embed, 기준표 없음 — MTEB 는 정적 표가 없다).

원천을 하루 한 번 확인해 새 항목을 골라 @work_assi_my_bot(시크릿 WORK_BOT_TOKEN)으로 보낸다.
  · arXiv        — 기술보고서가 모델 공개보다 먼저 나오는 경우가 많다(Granite Docling V2: 논문 11/27 → 모델 11/30).
                   arXiv 가 막히면(HTTP 403 등) Hugging Face 논문 검색으로 보완한다.
  · Hugging Face — 지켜보는 조직의 새 모델 + 키워드 인기순 검색(커뮤니티 양자화·재배포본 제외)
  · GitHub       — 핵심 저장소 릴리스, transformers·vLLM 의 모델 지원 PR, OmniDocBench 리더보드(README) 갱신
선별·정제(curate.py, 2026-12-02 지적 반영): 새 항목을 그대로 나열하지 않는다. 두 단계로 나눈다.
  ① 수집(이 스크립트, normal): 새 항목·원문·공식 리더보드 기준표를 data/inbox.json 에 올린다(이 단계는 발송하지 않음).
  ② 요약(예약 Claude 작업 07:52): BRIEF_RULES.md 대로 data/briefs.json 을 쓰고 tech_radar/.run 을 "send" 로 push.
  ③ 발송(이 스크립트, send): 근거에 없는 숫자는 지우고 중요도 3 이상만 '무엇·SOTA 대비·핵심 차이·우리 과제'로 보낸다.
     요약이 없는 항목은 보내지 않고 다음 날 다시. 요약 단계가 이틀 연속 비면 경보 1회.
     보낸 항목은 검증된 요약과 함께 data/archive.json 에 쌓는다(주간 요약 재료, 21일 보관).
     연결이 끊기면 다시 시도하고, 그래도 빠진 주제는 같은 날 send 를 다시 돌리면 그 주제만 이어 보낸다.
  ④ 주간 요약(2026-12-14 영길님 요청 "매주 월요일에는 직전 한주 요약해서 가장 중요한 정보들만 모아서 다시 한번 보내줘"):
     월요일 예약 Claude 작업이 WEEKLY_RULES.md 대로 지난주(월~일) 보관분에서 핵심을 골라 data/weekly.json 을 쓰고
     tech_radar/.run 을 "weekly" 로 push → 이 스크립트(weekly)가 검증해 보낸다. 같은 주는 한 번만, 결과는 data/weekly_latest.json.
규칙: 발송 창 KST 07:00~12:00 의 첫 실행만 수집(하루 1회), 보낼 항목이 없으면 보내지 않음,
      매월 첫 월요일에 보낸 것이 없으면 생존 신고 1회, 수집이 이틀 연속 전부 실패하면 그때만 경보.
아침 실행은 Brief Conductor 가 07:41 에 workflow_dispatch 로 깨운다(이 계정 cron 은 몇 시간씩 밀림 — cron 은 예비).

모드: normal(기본 — 수집해 inbox 저장, 상태 파일이 없으면 bootstrap) · dry_run(수집 미리보기, 저장 없음) ·
      bootstrap(첫 알림 — 최근 며칠 치를 모으고, 발송 때 지금 보이는 항목을 전부 '본 것'으로 기록) ·
      force(창·하루 1회 무시하고 수집) · redo(force + 오늘 이미 본 항목도 다시 모음 — 오늘 치를 다시 받을 때) ·
      redo_dry(redo 미리보기) · send(inbox+briefs → 검증·선별·발송) · check(briefs 점검만, 네트워크 없음) ·
      weekly(지난주 보관분 + weekly.json → 주간 요약 발송) · weekly_check(주간 후보 목록·weekly.json 점검·미리보기, 네트워크 없음)
메시지 머리줄: 항목마다 '발표 MM/DD'(KST)를 맨 앞에 붙인다(2026-12-04 영길님 지적 "발표날짜를 꼭 표시해줘").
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
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import curate  # noqa: E402

KST = timezone(timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(HERE, "settings.json")
STATE = os.path.join(HERE, "data", "state.json")
LATEST = os.path.join(HERE, "data", "latest.json")
INBOX = os.path.join(HERE, "data", "inbox.json")
BRIEFS = os.path.join(HERE, "data", "briefs.json")
MODES = ("normal", "dry_run", "bootstrap", "force", "redo", "redo_dry", "send", "check", "weekly", "weekly_check")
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
RETRY_WAITS = (2, 10, 30, 60)            # 텔레그램 발송 재시도 간격(초)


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
    """outage=True — 연결 실패·429·5xx 가 재시도 뒤에도 이어짐(메시지 내용이 아니라 네트워크·텔레그램 쪽 장애)."""

    def __init__(self, msg: str, outage: bool = False):
        super().__init__(msg)
        self.outage = outage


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
        except urllib.error.URLError as e:                # 연결·전송 단계 실패 — 서버가 받지 못했으니 다시 보내도 겹치지 않음
            return 0, {"description": f"연결 실패: {e.reason}", "unsent": True}
        except (TimeoutError, OSError) as e:              # 보낸 뒤 응답을 못 받음 — 전달됐는지 알 수 없음
            return 0, {"description": f"응답 없음: {type(e).__name__} {e}"}

    def post_json(self, url: str, obj: dict, headers: dict | None = None, timeout: int = 90) -> tuple[int, dict, dict]:
        """JSON POST. 응답이 JSON 이 아니면(빈 본문·HTML·스트림 등) 내용 앞부분을 message 에 담아 돌려준다."""
        h = {"User-Agent": UA, "Content-Type": "application/json", "Accept-Encoding": "identity", **(headers or {})}
        req = urllib.request.Request(url, data=json.dumps(obj).encode(), headers=h, method="POST")
        self.calls += 1
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json_body(r.read(), r.headers, r.geturl()), dict(r.headers)
        except urllib.error.HTTPError as e:
            try:
                raw = e.read()
            except OSError:
                raw = b""
            return e.code, json_body(raw, e.headers, url), dict(e.headers or {})
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return 0, {"message": f"{type(e).__name__} {str(e)[:120]}"}, {}


# ---------------- 공통 ----------------
def json_body(raw: bytes, headers, final_url: str = "") -> dict:
    text = (raw or b"").decode("utf-8", "replace").strip().lstrip("\ufeff")
    if not text:
        return {"message": "빈 응답"}
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else {"message": str(obj)[:200]}
    except ValueError:
        ct = (headers or {}).get("Content-Type", "") if headers else ""
        return {"message": f"JSON 아닌 응답(type {ct or '?'}, url {final_url[:80]}): {text[:160]!r}"}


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
                          f"https://arxiv.org/abs/{p['aid']}", p["published"], s, [f for f in facts if f],
                          {"abstract": p["abstract"][:3000]}))
    return items


def parse_hf_papers(rows: list) -> list[dict]:
    """Hugging Face 논문 검색 결과 → parse_arxiv 와 같은 모양(arXiv 가 막혔을 때 보완용)."""
    out = []
    for x in rows or []:
        p = x.get("paper") or x
        aid = str(p.get("id") or "")
        if not re.match(r"^\d{4}\.\d{4,5}$", aid):
            continue
        out.append({"aid": aid, "title": clip(p.get("title") or x.get("title") or "", 300),
                    "abstract": re.sub(r"\s+", " ", p.get("summary") or x.get("summary") or "").strip(),
                    "published": parse_ts(p.get("publishedAt") or x.get("publishedAt")), "cat": ""})
    return out


# ---------------- Hugging Face ----------------
def hf_url(**params) -> str:
    return HF_API + "?" + urllib.parse.urlencode(params) + "".join(f"&expand[]={e}" for e in HF_EXPAND)


def family(name: str, deriv_re: str) -> str:
    pat = re.compile(r"[-_.]" + deriv_re + r"$", re.I)
    prev = None
    while prev != name:
        prev, name = name, pat.sub("", name)
    return name


FULL_PRECISION_RE = re.compile(r"[-_.](bf16|fp16|fp32)(?=$|[-_.])", re.I)


def is_variant(name: str, deriv: re.Pattern) -> bool:
    """양자화·포맷 변형인가. 전정밀(BF16·FP16·FP32) 표기만 붙은 이름은 본 모델로 본다 — NVIDIA 는 본 모델을 '-BF16' 으로,
    양자화본을 '-NVFP4' 로 올려(Nemotron-3.5-Embed-8B-BF16·-NVFP4) 두 이름이 모두 변형으로 잡히면 계열째 빠진다."""
    return bool(deriv.search(FULL_PRECISION_RE.sub("", name)))


SIZE_RE = re.compile(r"[-_.](?:\d+(?:\.\d+)?[bmk](?:[-_.]?a\d+(?:\.\d+)?b)?|base|large|small|nano|micro|mini|tiny|medium|"
                     r"xs|xl|xxl|late)$", re.I)


def size_family(name: str) -> str:
    """크기만 다른 같은 계열(…-0.6B·-8B·-35B-A3B, …-base·-large·-nano)을 한 이름으로 — 주제 설정 group_sizes(2026-12-15 embed).
    임베딩·리랭커는 한 번에 여러 크기로 나와(WeMM-Embedding-Omni 5종·SPECTER3 4종) 요약 상한을 한 계열이 다 차지했다."""
    prev = None
    while prev != name:
        prev, name = name, SIZE_RE.sub("", name)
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
    sized = size_family if topic.get("group_sizes") else (lambda n: n)     # 크기별 모델을 한 계열로(주제 선택 설정)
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
            fams.setdefault((author.lower(), sized(family(name, cfg["derivative_re"])).lower()), []).append((r, when))
    for term, rows in by_search.items():
        for r in rows:
            author, name = (r["id"].split("/", 1) + [""])[:2]
            if author.lower() in watched or is_variant(name, deriv):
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
            fams.setdefault((author.lower(), sized(name).lower()), []).append((r, c))
    items = []
    for (who, fam), rows in fams.items():
        uniq = {r["id"]: (r, t) for r, t in rows}
        rows = list(uniq.values())
        if all(is_variant(x[0]["id"].split("/", 1)[-1], deriv) for x in rows):
            continue                      # 양자화·포맷 변형만 새로 올라온 계열(본 모델은 이미 공개됨)은 알리지 않는다
        by_likes = sorted(rows, key=lambda x: -(x[0].get("likes") or 0))
        base = [x for x in rows if x[0]["id"].split("/", 1)[-1].lower() == fam] or \
            [x for x in by_likes if not is_variant(x[0]["id"].split("/", 1)[-1], deriv)] or by_likes
        r, t = base[0]
        facts = model_facts(r)
        if len(rows) > 1:
            facts.append(f"+변형 {len(rows) - 1}")
        arx = next((x.split(":", 1)[1] for x in (r.get("tags") or []) if x.startswith("arxiv:")), None)
        if arx:
            facts.append(f"논문 {arx}")
        when = max(tt for _, tt in rows)
        # 메시지의 '발표 MM/DD'(2026-12-04 지적). HF 에는 공개 시각이 없어 본 모델 기준으로 고른다 — 지켜보는 조직은
        # 비공개로 먼저 만들고 나중에 공개하는 일이 많아(Granite Docling V2: 11/23 생성 → 11/30 공개) 마지막 수정 시각,
        # 그 밖은 만들 때 공개하는 경우가 많고 좋아요가 쌓인 뒤 늦게 잡히기도 해 생성 시각.
        created, modified = parse_ts(r.get("createdAt")), parse_ts(r.get("lastModified"))
        published = (modified if who in watched and modified else created) or t
        tags = r.get("tags") or []
        it = Item(f"hf:{r['id']}", topic["id"], "model", r["id"], f"https://huggingface.co/{r['id']}", when,
                  float(r.get("likes") or 0), facts,
                  {"variants": [x[0]["id"] for x in rows], "tags": [t for t in tags if ":" in t][:20],
                   "pipeline": r.get("pipeline_tag"), "arxiv": [t.split(":", 1)[1] for t in tags if t.startswith("arxiv:")],
                   "published": published.isoformat()})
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
                        r.get("html_url") or f"https://github.com/{repo}/releases", t, 0, facts,
                        {"repo": shown, "body": (r.get("body") or "")[:8000], "name": r.get("name") or ""}))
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
                        r.get("html_url") or "", t, 0, [t.astimezone(KST).strftime("%m/%d"), state],
                        {"body": (r.get("body") or "")[:4000]}))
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
                        [t.astimezone(KST).strftime("%m/%d")], {"repo": repo, "sha": c.get("sha") or ""}))
    return out


# ---------------- 수집 ----------------
def collect(cfg: dict, http: Http, now: datetime, windows: dict, out=print) -> tuple[list, dict]:
    """모든 원천을 돈다. 원천 하나가 실패해도 나머지는 계속한다. status[원천] = {ok, fail, errors}."""
    status = {k: {"ok": 0, "fail": 0, "errors": []} for k in ("arxiv", "papers", "hf", "github")}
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
            elif topic.get("papers_fallback"):          # arXiv 가 막힌 날(12/02 HTTP 403)은 HF 논문 검색으로 보완
                found: dict = {}
                for q in topic["papers_fallback"]:
                    rows = guard("papers", f"HF 논문 {q}", lambda q=q: http.get_json(
                        "https://huggingface.co/api/papers/search?" + urllib.parse.urlencode({"q": q})))
                    since = now - timedelta(days=windows["paper"])
                    for p in parse_hf_papers(rows or []):
                        if p["published"] and p["published"] >= since:     # 검색 결과엔 오래된 논문이 많다
                            found.setdefault(p["aid"], p)
                items += arxiv_items(topic, list(found.values()))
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


def select_new(items: list, seen: dict, now: datetime, windows: dict, topic_windows: dict | None = None) -> list:
    """창 안의 새 항목. 주제별 창(settings 의 topics[].lookback_days)이 있으면 그 값을 쓴다 — 2026-12-08 domain 주제를
    넣은 날 최근 4주 치 논문을 한 번에 보려고(본 항목은 다시 안 나오니 이후엔 매일 새 항목만)."""
    tw = topic_windows or {}
    return [it for it in items
            if it.id not in seen and it.when >= now - timedelta(days=tw.get(it.topic, windows)[it.kind])]


def topic_windows_for(cfg: dict, windows: dict) -> dict:
    return {t["id"]: {**windows, **(t.get("lookback_days") or {})} for t in cfg["topics"]}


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
def failure_note(status: dict) -> str:
    bad = [k for k, v in status.items() if v["fail"]]
    if not bad:
        return ""
    names = {"arxiv": "arXiv", "papers": "HF 논문 검색", "hf": "Hugging Face", "github": "GitHub"}
    parts = []
    for k in bad:
        s = f"{names.get(k, k)} {status[k]['fail']}건"
        if k == "arxiv" and status.get("papers", {}).get("ok"):
            s += "(HF 논문 검색으로 보완)"
        parts.append(s)
    return "일부 수집 실패: " + ", ".join(parts)


def first_monday(now: datetime) -> bool:
    return now.weekday() == 0 and now.day <= 7


# ---------------- 텔레그램 ----------------
def send_telegram(http: Http, token: str, chat_id: str, text: str, out=None) -> int:
    """한 통 보낸다. 연결 실패·429·5xx 는 기다렸다 다시 보낸다(2026-12-23 연결이 한 번 끊겨 뒤의 2건이 빠짐).
    보낸 뒤 응답만 못 받은 경우는 이미 전달됐을 수 있어 다시 보내지 않는다(같은 메시지 두 번 방지)."""
    for i in range(len(RETRY_WAITS) + 1):
        code, payload = http.post_form(f"https://api.telegram.org/bot{token}/sendMessage",
                                       {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                        "disable_web_page_preview": "true"})
        if code == 200 and payload.get("ok"):
            return int(payload["result"]["message_id"])
        desc = str(payload.get("description", ""))[:200].replace(token, "***")
        outage = bool(payload.get("unsent")) or code == 429 or code >= 500
        if not outage or i == len(RETRY_WAITS):
            break
        told = (payload.get("parameters") or {}).get("retry_after")
        wait = min(int(told), 60) if told else RETRY_WAITS[i]
        if out:
            out(f"[telegram] HTTP {code} {desc} — {wait}초 뒤 다시 보냄({i + 1}/{len(RETRY_WAITS)})")
        http.sleep(wait)
    hint = " — 텔레그램에서 봇 대화창의 '시작'을 눌러야 보낼 수 있어요" if code == 403 else ""
    raise SendError(f"HTTP {code} {desc}{hint}", outage=outage)


# ---------------- 실행 ----------------
def record_seen(seen: dict, ids, today: str) -> None:
    for i in ids:
        seen.setdefault(i, today)


def run(mode: str, http: Http, env: dict, now: datetime, cfg: dict | None = None,
        state_path: str = STATE, latest_path: str = LATEST, out=print,
        inbox_path: str = INBOX, briefs_path: str = BRIEFS) -> int:
    if mode not in MODES:
        out(f"알 수 없는 모드: {mode}")
        return 2
    cfg = cfg or load_json(SETTINGS)
    if mode == "check":
        return run_check(inbox_path, briefs_path, out)
    if mode == "weekly_check":
        return run_weekly_check(now, cfg, state_path, out)
    if mode == "weekly":
        return run_weekly(http, env, now, cfg, state_path, out)
    if mode == "send":
        return run_send(http, env, now, cfg, state_path, latest_path, out, inbox_path, briefs_path)
    return run_collect(mode, http, env, now, cfg, state_path, latest_path, out, inbox_path)


def run_collect(mode: str, http: Http, env: dict, now: datetime, cfg: dict, state_path: str, latest_path: str, out,
                inbox_path: str) -> int:
    """① 수집 — 새 항목과 근거를 inbox 에 올린다. 이 단계는 소식을 보내지 않는다(경보·생존 신고만)."""
    prev = load_json(state_path, None)
    if mode == "normal" and prev is None:
        mode = "bootstrap"
        out("상태 파일이 없어 첫 알림(bootstrap)으로 실행")
    st = prev or {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0}
    st.setdefault("seen", {})
    today = now.strftime("%Y-%m-%d")
    dry = mode in ("dry_run", "redo_dry")
    if mode == "normal":
        if st.get("processed_date") == today:
            out(f"오늘({today}) 이미 수집함 — 종료")
            return 0
        if not in_window(now, cfg["send_window_kst"]):
            out(f"발송 창 {cfg['send_window_kst'][0]}~{cfg['send_window_kst'][1]} 밖({now:%H:%M}) — 다음 아침으로 넘김")
            return 0
    token = env.get("WORK_BOT_TOKEN") or ""
    chat = env.get("WORK_CHAT_ID") or env.get("TELEGRAM_CHAT_ID") or ""
    b = cfg.get("brief", {})

    # 지난 inbox 가 요약·발송되지 않았으면(예약 Claude 작업 실패) 날짜 단위로 센다 — 이틀 연속이면 경보 1회
    last = st.get("inbox") or {}
    if not dry and last.get("date") and last.get("date") != today and last.get("n", 0) > 0 \
            and st.get("sent_inbox_date") != last.get("date"):
        if st.get("brief_fail_day") != last["date"]:
            st["brief_fail_days"] = int(st.get("brief_fail_days", 0)) + 1
            st["brief_fail_day"] = last["date"]
        out(f"::warning::{last['date']} inbox({last['n']}건)가 요약·발송되지 않음 — {st['brief_fail_days']}일째")
        if st["brief_fail_days"] >= int(b.get("fail_alert_days", 2)) and token and chat and not st.get("brief_alerted"):
            try:
                send_telegram(http, token, chat, f"<b>기술 레이더</b> · 선별·요약 단계 {st['brief_fail_days']}일 연속 비어 있음\n"
                              "수집은 되고 있지만 요약(예약 작업)이 올라오지 않아 소식을 보내지 못했어요. "
                              "밀린 항목은 다음 요약 때 함께 다뤄요.")
                st["brief_alerted"] = True
            except SendError as e:
                out(f"경보 발송 실패: {e}")

    windows = cfg["bootstrap_days"] if mode == "bootstrap" else cfg["lookback_days"]
    items, status = collect(cfg, http, now, windows, out=out)
    out("수집 " + " · ".join(f"{k} 성공 {v['ok']}/실패 {v['fail']}" for k, v in status.items()) + f" · 후보 {len(items)}건")

    # 전 원천 실패: 1회는 기록만, 2회 연속부터 경보 1번 + 실패 종료(멱등하게 다음 실행에서 다시 시도)
    if not any(v["ok"] for v in status.values()):
        if dry:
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

    seen_for_select = st["seen"]
    if mode in ("redo", "redo_dry"):                     # 오늘 본 항목도 다시 모은다(형식 변경 뒤 오늘 치 재발송용)
        seen_for_select = {k: v for k, v in st["seen"].items() if v != today}
    new = select_new(items, seen_for_select, now, windows, topic_windows_for(cfg, windows))
    topics = []
    for topic in cfg["topics"]:
        its = [i for i in new if i.topic == topic["id"]]
        if not its:
            continue
        enrich_sizes(its, http, int(b.get("max_items_per_topic", 12)), cfg.get("min_param_show", 50_000_000))
        ref = curate.load_reference(topic, http, out)
        topics.append(curate.make_inbox_topic(topic, its, http, ref, cfg))
    inbox = {"date": today, "made_at_kst": now.strftime("%Y-%m-%d %H:%M"), "mode": mode,
             "note": failure_note(status), "first": mode == "bootstrap",
             "bootstrap_seen": [i.id for i in items] if mode == "bootstrap" else [], "topics": topics}
    n = sum(len(t["items"]) for t in topics)
    for t in topics:
        out(f"[inbox] {t['id']}: 후보 {t['n_candidates']} → 요약 대상 {len(t['items'])} · 묶음 {len(t['covered'])} · "
            f"다음 날로 {len(t['over_cap'])}")
        for e in t["items"]:
            out(f"   - {e['item']['id']} (근거 {len(e['evidence'])}자)")
    if dry:
        out(f"DRY RUN — 저장 없음 (새 항목 {len(new)}건, 요약 대상 {n}건)")
        return 0

    month = now.strftime("%Y-%m")
    if n == 0 and mode in ("normal", "force") and first_monday(now) and st.get("heartbeat_month") != month and token and chat:
        recent = [x for x in st.get("sent_log", []) if x.get("date", "") >= (now - timedelta(days=30)).strftime("%Y-%m-%d")]
        cnt = {t["id"]: sum(x.get("count", 0) for x in recent if x.get("topic") == t["id"]) for t in cfg["topics"]}
        try:
            per_topic = " · ".join(f"{esc(t.get('short') or t['title'])} {cnt.get(t['id'], 0)}건" for t in cfg["topics"])
            send_telegram(http, token, chat, f"<b>기술 레이더</b> · {now:%m/%d}({WD[now.weekday()]})\n정상 동작 중이에요. "
                                             f"지난 30일 알림 {per_topic}")
            st["heartbeat_month"] = month
        except SendError as e:
            out(f"생존 신고 발송 실패: {e}")

    save_json(inbox_path, inbox)
    if mode in ("redo", "force") and st.get("sent_inbox_date") == today:
        st.pop("sent_inbox_date")                        # 오늘 치를 다시 모았으면 다시 보낼 수 있게
    st.update({"inbox": {"date": today, "n": n, "made_at_kst": inbox["made_at_kst"]}, "processed_date": today,
               "consecutive_fail": 0, "fail_alerted": False})
    save_json(state_path, st)
    save_json(latest_path, {"as_of_kst": inbox["made_at_kst"], "stage": "collect", "mode": mode, "status": status,
                            "candidates": len(items), "inbox": {t["id"]: [e["item"]["id"] for e in t["items"]] for t in topics}})
    out(f"[inbox] 저장 — 요약 대상 {n}건. 예약 Claude 작업이 briefs.json 을 올리면 send 로 발송")
    return 0


def run_check(inbox_path: str, briefs_path: str, out) -> int:
    """요약 파일 점검(예약 Claude 작업이 push 전에 돌림). 네트워크·상태 변경 없음."""
    inbox, briefs = load_json(inbox_path), load_json(briefs_path)
    probs = curate.check_briefs(inbox, briefs)
    n = sum(len(t.get("items", [])) for t in (inbox or {}).get("topics", []))
    for p in probs:
        out("문제: " + p)
    out(f"점검 결과: 항목 {n}건 · 문제 {len(probs)}개" + (" — 그대로 push 하면 됩니다" if not probs else ""))
    return 1 if probs else 0


def run_send(http: Http, env: dict, now: datetime, cfg: dict, state_path: str, latest_path: str, out,
             inbox_path: str, briefs_path: str) -> int:
    """③ 발송 — inbox 와 briefs 로 메시지를 만들어 보낸다. 요약이 하나도 없으면 아무것도 보내지 않는다."""
    st = load_json(state_path, None) or {"version": 1, "seen": {}, "sent_log": [], "consecutive_fail": 0}
    st.setdefault("seen", {})
    inbox, briefs = load_json(inbox_path), load_json(briefs_path)
    today = now.strftime("%Y-%m-%d")
    if not inbox or inbox.get("date", "") < (now - timedelta(days=1)).strftime("%Y-%m-%d"):
        out(f"::error::보낼 inbox 가 없거나 오래됨({(inbox or {}).get('date')}) — 발송 안 함")
        return 1
    day = inbox["date"]
    if st.get("sent_inbox_date") == day:
        out(f"{day} inbox 는 이미 발송함 — 종료")
        return 0
    if not briefs or briefs.get("date") != day:
        out(f"::error::{day} 요약(briefs.json)이 없음 — 나열해서 보내지 않고 종료")
        return 1
    b = cfg.get("brief", {})
    topics_cfg = {t["id"]: t for t in cfg["topics"]}
    results = []                                          # (topic_cfg, inbox_topic, Brief)
    for t in inbox.get("topics", []):
        br = curate.apply_briefs(t, briefs.get("items") or {}, cfg, out)
        results.append((topics_cfg.get(t["id"], {"id": t["id"], "title": t["title"]}), t, br))
        out(f"[선별] {t['id']}: 후보 {t['n_candidates']} → 선별 {len(br.kept)} · 제외 {len(br.dropped)} · "
            f"묶음 {len(br.covered)} · 보류 {len(br.failed) + len(br.skipped)}")
    summarized = any(br.kept or br.dropped for _, _, br in results)
    if results and not summarized:
        out(f"::error::{day} inbox 항목에 맞는 요약이 하나도 없음 — 발송 안 함")
        return 1
    with_msg = [r for r in results if r[2].kept]
    msgs = []
    for n, (tc, t, br) in enumerate(with_msg):
        note = inbox.get("note", "") if n == len(with_msg) - 1 else ""
        msgs.append((t["id"], br, curate.build_brief(tc, br, t["n_candidates"], t.get("reference_headline", ""), now,
                                                     note=note, first=bool(inbox.get("first")), limit=MSG_LIMIT)))
    for _, _, text in msgs:
        out("----- 메시지 -----\n" + text)
    token = env.get("WORK_BOT_TOKEN") or ""
    chat = env.get("WORK_CHAT_ID") or env.get("TELEGRAM_CHAT_ID") or ""
    if msgs and not (token and chat):
        out("::warning::WORK_BOT_TOKEN 또는 TELEGRAM_CHAT_ID 시크릿이 없어 발송을 건너뜀 — 다시 send 하면 보냄")
        return 0

    # 같은 날 앞선 send 가 중간에 끊겼으면 빠진 주제만 이어 보낸다. settled = 그때 상태 파일에 이미 기록한 주제
    prev = load_json(latest_path, None) or {}
    again = prev.get("stage") == "send" and prev.get("inbox_date") == day
    done = {x["topic"]: x for x in prev.get("sent", [])} if again else {}
    settled = set(done) | {t for t, v in prev.get("brief", {}).items() if again and not v.get("kept")}

    code = 0
    sent, sent_topics = [], set()
    sent_log = st.get("sent_log", [])
    for tid, br, text in msgs:
        if tid in done:
            out(f"[telegram] 이미 보냄 ({tid}, message_id {done[tid].get('message_id')}) — 건너뜀")
            continue
        try:
            mid = send_telegram(http, token, chat, text, out)
            out(f"[telegram] 발송 완료 ({tid}, message_id {mid})")
            sent.append({"topic": tid, "message_id": mid, "at_kst": datetime.now(KST).strftime("%H:%M:%S")})
            sent_topics.add(tid)
            sent_log.append({"date": today, "topic": tid, "count": len(br.kept)})
        except SendError as e:
            out(f"::error::[telegram] 발송 실패 ({tid}): {e}")
            code = 1
            if e.outage:                                  # 재시도까지 다 실패한 장애 — 나머지도 같으니 멈춘다(다시 send 하면 이어짐)
                break
    if sent_topics:                                       # 주간 요약 재료 — 실제로 보낸 메시지에 실린 항목만
        archive_sent(results, {tid: text for tid, _, text in msgs if tid in sent_topics}, day, now, cfg, state_path, out)
    keep_after = (now - timedelta(days=cfg["seen_keep_days"])).strftime("%Y-%m-%d")
    seen = {k: v for k, v in st["seen"].items() if v >= keep_after}
    retry = {k: v for k, v in st.get("retry", {}).items() if k not in seen}
    for _, t, br in results:
        if t["id"] in settled:
            continue                                      # 앞선 send 에서 이미 기록 — 보류 횟수를 두 번 세지 않는다
        if br.kept and t["id"] not in sent_topics:
            continue                                      # 발송 실패한 주제는 다음에 통째로 다시
        record_seen(seen, br.judged_ids(), today)
        for it in br.failed + br.skipped:                 # 요약이 빠진 항목은 이틀까지 다시 다루고 그 뒤엔 접는다
            retry[it.id] = int(retry.get(it.id, 0)) + 1
            if retry[it.id] >= int(b.get("pending_max_days", 2)):
                out(f"[보류 종료] {it.title} — {retry[it.id]}회 요약 없이 지나가 접음")
                seen.setdefault(it.id, today)
                retry.pop(it.id, None)
    if code == 0:
        record_seen(seen, [i for i in inbox.get("bootstrap_seen", []) if i not in retry], today)
        st.update({"sent_inbox_date": day, "brief_fail_days": 0, "brief_alerted": False})
    st.update({"seen": seen, "retry": retry,
               "sent_log": [x for x in sent_log if x.get("date", "") >= (now - timedelta(days=60)).strftime("%Y-%m-%d")]})
    save_json(state_path, st)
    save_json(latest_path, {
        "as_of_kst": now.strftime("%Y-%m-%d %H:%M"), "stage": "send", "inbox_date": day, "briefs_by": briefs.get("by"),
        "brief": {t["id"]: {"kept": [[i.id, s["importance"]] for i, s in br.kept],
                            "dropped": [[i.id, r] for i, r in br.dropped],
                            "pending": [i.id for i in br.failed + br.skipped]} for _, t, br in results},
        "sent": list(done.values()) + sent, "messages": [m[2] for m in msgs]})
    return code


def weekly_paths(state_path: str) -> tuple[str, str, str]:
    """주간 요약 파일은 상태 파일과 같은 폴더(data/)에 둔다 — 보관분 · 주간 선별 · 주간 결과."""
    d = os.path.dirname(os.path.abspath(state_path))
    return os.path.join(d, "archive.json"), os.path.join(d, "weekly.json"), os.path.join(d, "weekly_latest.json")


def archive_sent(results: list, sent_texts: dict, day: str, now: datetime, cfg: dict, state_path: str, out) -> None:
    """일일 발송이 실제로 보낸 항목을 검증된 요약과 함께 archive.json 에 쌓는다. 실패해도 발송 기록은 막지 않는다.
    메시지 길이 때문에 '중요도 낮아 생략'으로 빠진 항목은 링크가 메시지에 없으므로 보관하지 않는다."""
    try:
        arc_path = weekly_paths(state_path)[0]
        wc = curate.weekly_cfg(cfg)
        entries = [curate.archive_entry(day, t["id"], it, s)
                   for _, t, br in results if t["id"] in sent_texts for it, s in br.kept
                   if curate.esc(it.url) in sent_texts[t["id"]]]
        keep_after = (now - timedelta(days=int(wc["archive_keep_days"]))).strftime("%Y-%m-%d")
        save_json(arc_path, curate.archive_add(load_json(arc_path, None), entries, keep_after))
        out(f"[보관] 주간 요약용 {len(entries)}건 ({day})")
    except Exception as e:  # noqa: BLE001
        out(f"::warning::주간 요약용 보관 실패: {e}")


def run_weekly(http: Http, env: dict, now: datetime, cfg: dict, state_path: str, out) -> int:
    """④ 주간 요약 — 지난주(월~일) 일일 발송분 중 핵심을 다시 보낸다. 같은 주는 한 번만.
    weekly.json(예약 Claude 작업)이 없거나 틀리면 중요도 순 기본 선별. state.json 은 건드리지 않는다(일일 흐름과 분리)."""
    arc_path, wk_path, wl_path = weekly_paths(state_path)
    start, end = curate.last_week(now)
    prev = load_json(wl_path, None) or {}
    if prev.get("week_start") == start and prev.get("ok"):
        out(f"{start}~{end} 주간 요약은 이미 처리함 — 종료")
        return 0
    wc = curate.weekly_cfg(cfg)
    order = [t["id"] for t in cfg["topics"]]
    cands = curate.weekly_candidates(load_json(arc_path, None), start, end)
    picks, summary, by = curate.apply_weekly(cands, load_json(wk_path, None), start, wc, order, out)
    msgs = curate.build_weekly(picks, summary, cands, start, end, cfg["topics"], by=by, limit=MSG_LIMIT) if picks else []
    out(f"[주간] {start}~{end} 발송분 {len(cands)}건 → 핵심 {len(picks)}건 (선별 {by}) · 메시지 {len(msgs)}통")
    for m in msgs:
        out("----- 주간 메시지 -----\n" + m)
    token = env.get("WORK_BOT_TOKEN") or ""
    chat = env.get("WORK_CHAT_ID") or env.get("TELEGRAM_CHAT_ID") or ""
    if msgs and not (token and chat):
        out("::warning::WORK_BOT_TOKEN 또는 TELEGRAM_CHAT_ID 시크릿이 없어 주간 요약 발송을 건너뜀 — 다시 weekly 하면 보냄")
        return 0
    # 같은 주 앞선 발송이 중간에 끊겼고 내용이 그대로면 이미 나간 통은 건너뛰고 이어 보낸다
    sent = list(prev.get("sent", [])) if prev.get("week_start") == start and prev.get("messages") == msgs else []
    code = 0
    for text in msgs[len(sent):]:
        try:
            mid = send_telegram(http, token, chat, text, out)
            out(f"[telegram] 주간 요약 발송 완료 (message_id {mid})")
            sent.append({"message_id": mid, "at_kst": datetime.now(KST).strftime("%H:%M:%S")})
        except SendError as e:
            out(f"::error::[telegram] 주간 요약 발송 실패: {e}")
            code = 1
            break
    save_json(wl_path, {
        "as_of_kst": now.strftime("%Y-%m-%d %H:%M"), "stage": "weekly", "week_start": start, "week_end": end,
        "by": by, "ok": code == 0, "n_candidates": len(cands),
        "picks": [[e["item"]["id"], e["topic"], e["s"].get("importance")] for e in picks],
        "summary": summary, "sent": sent, "messages": msgs})
    return code


def run_weekly_check(now: datetime, cfg: dict, state_path: str, out) -> int:
    """주간 선별 점검(예약 Claude 작업이 push 전에 돌림) — 지난주 후보를 보여 주고 weekly.json 을 점검한다.
    문제가 없으면 보낼 메시지를 미리 보여 준다. 네트워크·상태 변경 없음."""
    arc_path, wk_path, _ = weekly_paths(state_path)
    start, end = curate.last_week(now)
    wc = curate.weekly_cfg(cfg)
    order = [t["id"] for t in cfg["topics"]]
    cands = curate.weekly_candidates(load_json(arc_path, None), start, end)
    out(f"[후보] {start}~{end} 일일 발송분 {len(cands)}건 — 상한 {wc['max_picks']}건 · 주제당 {wc['max_per_topic']}건")
    for e in sorted(cands, key=lambda e: (curate._topic_idx(order, e["topic"]), -curate._imp(e), e["date"])):
        it = curate.item_from_dict(e["item"])
        out(f"- [{e['topic']}] 중요도 {e['s'].get('importance')} · 발송 {e['date'][5:]} · {it.id} · "
            f"{curate.display_name(it)} ({curate.KIND_KO.get(it.kind, it.kind)})")
        for k, lab in zip(curate.FIELDS, curate.LABELS.get(it.kind, curate.LABELS["model"])):
            if e["s"].get(k):
                out(f"    {lab} — {e['s'][k]}")
    if not cands:
        out("점검 결과: 지난주 발송분 없음 — 주간 요약을 보내지 않습니다")
        return 0
    weekly = load_json(wk_path, None)
    probs = curate.check_weekly(cands, weekly, start, wc)
    for p in probs:
        out("문제: " + p)
    out(f"점검 결과: 후보 {len(cands)}건 · 문제 {len(probs)}개" + (" — 그대로 push 하면 됩니다" if not probs else ""))
    if not probs:
        picks, summary, by = curate.apply_weekly(cands, weekly, start, wc, order, out)
        for m in curate.build_weekly(picks, summary, cands, start, end, cfg["topics"], by=by, limit=MSG_LIMIT):
            out("----- 미리보기 -----\n" + m)
    return 1 if probs else 0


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
