# -*- coding: utf-8 -*-
"""Publish a rendered US close briefing.

python3 publish.py <session> <narrative.json> [--send] [--kind daily]
  default: dashboard only (2026-12-30 영길님 요청: 메시지 중지, 대시보드만 계속 갱신)
    1. docs/us-close/<session>/{index.html,img/*.png}, docs/us-close/index.html (latest), archive.html -> push
    2. waits until GitHub Pages serves this build ("PAGE OK")
    us_close/data/latest.json (Brief Hub outbox) is left untouched, so nothing goes to Telegram
  --send: also writes the outbox {text, caption, photos} -> Brief Hub sends album + text,
    then confirms brief_hub/data/sent.json recorded the outbox id ("SENT OK")
"""
import argparse, base64, json, os, shutil, subprocess, sys, time, urllib.request, atexit, tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render  # noqa: E402

REPO = "jinhae8971/korea-etf-calmar"
CLONE = tempfile.mkdtemp(prefix="kec_publish_")       # fresh clone per run, removed on exit: no long-lived checkout
atexit.register(shutil.rmtree, CLONE, True)


def fresh_clone():
    """Shallow-clone main into CLONE. Commits made there use the global git identity and signing key."""
    if os.path.isdir(os.path.join(CLONE, ".git")):
        return
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "main", f"https://github.com/{REPO}", CLONE],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"clone failed (add_repo {REPO} push first?): {r.stderr.strip()[:300]}")
API = f"https://api.github.com/repos/{REPO}"
KST = timezone(timedelta(hours=9))


def sh(*cmd, check=True):
    r = subprocess.run(cmd, cwd=CLONE, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def api(path):
    req = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "us-close"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def page_live(d, img, tries=30, wait=15):
    """True once GitHub Pages serves this very build (session title + generated time) and its first chart."""
    want = (f"<title>미증시 마감 브리핑 {d['session']}</title>", f"생성 {d['generated_kst']} KST")
    for _ in range(tries):
        time.sleep(wait)
        try:
            hd = {"User-Agent": "us-close", "Cache-Control": "no-cache"}
            q = f"?v={int(time.time())}"
            with urllib.request.urlopen(urllib.request.Request(render.REPORT_URL + q, headers=hd), timeout=20) as r:
                body = r.read().decode("utf-8", "replace")
            if not all(w in body for w in want):
                continue
            with urllib.request.urlopen(urllib.request.Request(
                    f"{render.REPORT_URL}{d['session']}/img/{img}{q}", headers=hd), timeout=20) as r:
                return r.status == 200
        except Exception:  # noqa: BLE001  (deploy in progress)
            continue
    return False


def keep_narrative(path, session):
    """Local copy after a successful publish, so `brief.py --due` knows this session is done."""
    dst = os.path.join(os.path.dirname(HERE), "narratives", f"{session}.json")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.abspath(path) != dst:
        shutil.copy(path, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session"); ap.add_argument("narrative"); ap.add_argument("--kind", default="daily"); ap.add_argument("--text-only", action="store_true")
    ap.add_argument("--send", action="store_true", help="also send to Telegram through Brief Hub (off since 2026-12-30)")
    a = ap.parse_args()
    sdir = os.path.join(HERE, "out", a.session)
    render.main(a.session, a.narrative, telegram_limit=a.send)
    d = json.load(open(os.path.join(sdir, "data.json")))
    n = json.load(open(a.narrative))
    imgs = sorted(os.listdir(os.path.join(sdir, "img")))
    fresh_clone()

    base = os.path.join(CLONE, "docs", "us-close")
    day = os.path.join(base, a.session)
    os.makedirs(os.path.join(day, "img"), exist_ok=True)
    for f in imgs:
        shutil.copy(os.path.join(sdir, "img", f), os.path.join(day, "img", f))
    open(os.path.join(day, "index.html"), "w").write(render.report(d, n, imgs, "img/").replace("href='archive.html'", "href='../archive.html'"))
    open(os.path.join(base, "index.html"), "w").write(render.report(d, n, imgs, f"{a.session}/img/"))
    days = sorted([x for x in os.listdir(base) if x[:2] == "20" and os.path.isdir(os.path.join(base, x))], reverse=True)
    open(os.path.join(base, "archive.html"), "w").write(
        "<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>미증시 마감 브리핑 지난 호</title><style>{render.CSS}</style><main><h1>지난 브리핑</h1><ul>"
        + "".join(f"<li><a href='{x}/'>{x}</a></li>" for x in days) + "</ul><p><a href='./'>최신 브리핑</a></p></main>")

    # engine backup (this workspace can be reset): code + runbook + probability/snapshot state
    eng = os.path.join(CLONE, "us_close", "engine")
    mb = os.path.dirname(HERE)
    # last two indicator snapshots: a fresh workspace needs the previous one for day-over-day signals
    snaps = sorted(f for f in os.listdir(os.path.join(mb, "state")) if f.startswith("snap_"))[-2:]
    old = os.path.join(eng, "state")
    for f in (os.listdir(old) if os.path.isdir(old) else []):
        if f.startswith("snap_") and f not in snaps:
            os.remove(os.path.join(old, f))
    for src, dst in [(os.path.join(mb, "brief.py"), "brief.py"), (os.path.join(mb, "RUNBOOK.md"), "RUNBOOK.md")] + \
            [(os.path.join(HERE, f), f"usclose/{f}") for f in os.listdir(HERE) if f.endswith(".py")] + \
            [(os.path.join(HERE, "state", f), f"usclose/state/{f}") for f in os.listdir(os.path.join(HERE, "state"))] + \
            [(os.path.join(mb, "state", f), f"state/{f}") for f in os.listdir(os.path.join(mb, "state"))
             if f.startswith("probs_") or f in snaps] + \
            [(a.narrative, f"narratives/{a.session}.json")]:
        os.makedirs(os.path.dirname(os.path.join(eng, dst)), exist_ok=True)
        shutil.copy(src, os.path.join(eng, dst))

    oid = f"us_close:{a.session}:{a.kind}"
    paths = ["docs/us-close", "us_close/engine"]
    if a.send:
        out = {"as_of_kst": datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00"), "session": a.session,
               "report": render.REPORT_URL + f"{a.session}/",
               "outbox": {"id": oid, "kind": a.kind,
                          "text": open(os.path.join(sdir, "telegram.html")).read(),
                          "caption": open(os.path.join(sdir, "caption.html")).read(),
                          "photos": [] if a.text_only else [f"docs/us-close/{a.session}/img/{f}" for f in imgs]}}
        os.makedirs(os.path.join(CLONE, "us_close", "data"), exist_ok=True)
        json.dump(out, open(os.path.join(CLONE, "us_close", "data", "latest.json"), "w"), ensure_ascii=False, indent=1)
        paths.append("us_close/data/latest.json")
    sh("git", "add", "-A", *paths)
    if not sh("git", "status", "--porcelain"):
        print("nothing to publish"); return
    sh("git",
       "commit", "-m", f"data(us-close): {a.session} {a.kind if a.send else 'dashboard'}",
       *(["-m", os.environ["COMMIT_TRAILER"]] if os.environ.get("COMMIT_TRAILER") else []))
    for i in range(4):
        try:
            sh("git", "push", "origin", "HEAD:main"); break
        except RuntimeError:
            if i == 3:
                raise
            sh("git", "pull", "--rebase", "--depth", "1", "origin", "main", check=False); time.sleep(5)
    sha = sh("git", "rev-parse", "HEAD")
    print("pushed", sha[:7], oid if a.send else f"{a.session} dashboard only, no Telegram")
    if not a.send:
        if not page_live(d, imgs[0]):
            sys.exit(f"pushed {sha[:7]} but the page does not show {a.session} yet: {render.REPORT_URL}")
        keep_narrative(a.narrative, a.session)
        print("PAGE OK", a.session, "·", render.REPORT_URL); return
    run = None
    for _ in range(40):
        time.sleep(15)
        runs = api("/actions/workflows/brief-hub.yml/runs?per_page=10").get("workflow_runs", [])
        run = next((r for r in runs if r["head_sha"] == sha), None)
        if run and run["status"] == "completed":
            break
    if not run:
        sys.exit("hub run not found — check Actions")
    print("hub run", run["html_url"], run["conclusion"])
    for _ in range(12):
        st = json.loads(base64.b64decode(api("/contents/brief_hub/data/sent.json?ref=main")["content"]))
        if st.get("us_close", {}).get("last_key") == oid:
            keep_narrative(a.narrative, a.session)
            print("SENT OK", oid, "·", render.REPORT_URL); return
        time.sleep(10)
    sys.exit(f"hub finished ({run['conclusion']}) but sent.json has no {oid}")


if __name__ == "__main__":
    main()
